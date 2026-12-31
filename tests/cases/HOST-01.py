import time
import unittest

from agents import issue_code, pair, report
from chromium import dashboard
from hardware import hardware_reports, monitor, observe, ordered_reports, panel, paths, sensor_tree
from hub import docker, installation, native_arch
from web import Client

STORY = "STORY:HOST-01"
ETHERNET = ("ethernet", "en1")
FIRST = ("rdma", "mlx5_0:1")
SECOND = ("rdma", "mlx5_0:2")


class SamplingHistory(unittest.TestCase):
    def test_a_late_poll_keeps_the_first_sample_and_transient_readings(self) -> None:
        samples = [report("driver", i, measurements=values) for i, values in enumerate(
            [{}, {"gpu_watts": 12.345}, {}, {"gpu_watts": 32.125}], 1)]
        agent = {"name": "Sensor", "latest": samples[-1], "points": [{"observation": item} for item in samples]}
        self.assertEqual([item["measurements"].get("gpu_watts") for item in ordered_reports(agent)],
                         [None, 12.345, None, 32.125])

    def test_a_late_poll_rejects_lost_repeated_or_reordered_ticks_and_sequences(self) -> None:
        for field in ("sequence", "tick"):
            for numbers in ([2, 3], [1, 3], [1, 1, 2], [1, 3, 2]):
                with self.subTest(field=field, numbers=numbers):
                    samples = [report("driver", i) | {field: value} for i, value in enumerate(numbers, 1)]
                    agent = {"name": "Sensor", "latest": samples[-1], "points": [{"observation": s} for s in samples]}
                    with self.assertRaisesRegex(AssertionError, "expected report"):
                        ordered_reports(agent)

    def test_latest_cannot_fill_in_a_missing_tail_of_history(self) -> None:
        agent = {"name": "Sensor", "latest": report("driver", 2), "points": [{"observation": report("driver", 1)}]}
        with self.assertRaisesRegex(AssertionError, "expected report 2"):
            ordered_reports(agent)


class Hardware(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.hub = cls.enterClassContext(installation(native_arch()))
        cls.hub.init()
        cls.browser = cls.enterClassContext(dashboard(cls.hub))
        cls.sensors = cls.enterClassContext(sensor_tree())
        cls.admin = Client(cls.hub)
        cls.admin.sign_in()
        cls.browser.sign_in(cls.hub)

    def test_shared_gpu_counters_require_fresh_valid_data_and_recover(self) -> None:
        self.addCleanup(self.sensors.change, "rm -f gb10")
        self.sensors.gpu_sample(1, 90, 90000, 50)
        name = "Shared GPU readings"
        updates = {2: (0, 12345, 54.5), 4: (101, 19300, 62), 8: (84, 44250, 66)}
        markers = {"thermal/thermal_zone7/temp": [tick * 1000 for tick in range(1, 9)]}
        with self.sensors.sampled_counters(markers, pages=updates), \
                monitor(self.admin, name, self.sensors, gpu=True):
            reports = hardware_reports(self.admin, name, 9)
            for item in reports[:8]:
                self.assertEqual(item["measurements"]["system_celsius"], item["tick"])
            first, _, current, _, partial, _, stale, _, restored = reports[:9]
            self.assertNotIn("gpu_pct", first["measurements"])
            self.assertNotIn("gpu_watts", first["measurements"])
            self.assertEqual(first["measurements"]["gpu_celsius"], 59.25)
            self.assertEqual(current["measurements"]["gpu_pct"], 0)
            self.assertEqual(current["measurements"]["gpu_watts"], 12.345)
            self.assertEqual(current["measurements"]["gpu_celsius"], 54.5)
            self.assertNotIn("gpu_pct", partial["measurements"])
            self.assertEqual(partial["measurements"]["gpu_watts"], 19.3)
            self.assertEqual(partial["measurements"]["gpu_celsius"], 62)
            self.assertNotIn("gpu_pct", stale["measurements"])
            self.assertNotIn("gpu_watts", stale["measurements"])
            self.assertEqual(stale["measurements"]["gpu_celsius"], 59.25)
            self.assertIn("memory_available", stale["measurements"])
            self.assertEqual(restored["measurements"]["gpu_pct"], 84)
            self.assertEqual(restored["measurements"]["gpu_watts"], 44.25)
            self.assertEqual(restored["measurements"]["gpu_celsius"], 66)

    def test_native_driver_first_sample_transfer_and_independent_reset(self) -> None:
        name = "Compute"
        counters = {
            "infiniband/mlx5_0/ports/1/counters/port_rcv_data": [2097152, 2097152, 3145728, 2],
            "net/en1/statistics/rx_bytes": [8388608, 8388608, 12582912, 12582912],
        }
        with self.sensors.sampled_counters(counters), monitor(self.admin, name, self.sensors, gpu=True):
            first, second, transfer, reset = hardware_reports(self.admin, name, 4)[:4]
            self.assertEqual(first["sequence"], 1)
            values = first["measurements"]
            self.assertEqual(values["system_celsius"], 61.5)
            self.assertEqual(values["gpu_celsius"], 63)
            self.assertEqual(values["gpu_watts"], 32.125)
            self.assertEqual(values["gpu_pct"], 75)
            network = paths(values)
            self.assertEqual(set(network), {ETHERNET, FIRST, SECOND})
            self.assertEqual(network[FIRST]["link"], "ACTIVE")
            self.assertEqual(network[SECOND]["link"], "DOWN")
            for item in network.values():
                self.assertNotIn("rx_bps", item)
                self.assertNotIn("tx_bps", item)
            self.assertEqual(paths(second["measurements"])[FIRST]["rx_bps"], 0)
            results = paths(transfer["measurements"])
            for key in (ETHERNET, FIRST):
                self.assertAlmostEqual(results[key]["rx_bps"], 4 << 20, delta=0.25 * (4 << 20))
                self.assertEqual(results[key]["tx_bps"], 0)
            self.assertEqual(results[SECOND]["rx_bps"], 0)
            results = paths(reset["measurements"])
            self.assertNotIn("rx_bps", results[FIRST])
            self.assertEqual(results[FIRST]["tx_bps"], 0)
            self.assertEqual(results[ETHERNET]["rx_bps"], 0)

    def test_container_interfaces_never_hide_a_physical_port(self) -> None:
        name = "Container host"
        self.addCleanup(self.sensors.change, "rm -rf virtual net/veth* net/br*")
        self.sensors.change("""
            for number in $(seq 1 40); do
                for port in veth$number br$number; do
                    mkdir -p virtual/net/$port/statistics
                    echo 1 > virtual/net/$port/type
                    echo $((number + 100)) > virtual/net/$port/ifindex
                    echo 0 > virtual/net/$port/statistics/rx_bytes
                    echo 0 > virtual/net/$port/statistics/tx_bytes
                    ln -s ../virtual/net/$port net/$port
                done
                ln -s ../br$number virtual/net/veth$number/master
            done
        """)
        with monitor(self.admin, name, self.sensors):
            network = paths(observe(self.admin, name, 1)["latest"]["measurements"])
        self.assertLessEqual({ETHERNET, FIRST, SECOND}, set(network))
        self.assertEqual(network[ETHERNET]["rx_bps"], 0)
        self.assertEqual(len(network), 32)
        self.assertFalse([port for _, port in network if port.startswith("veth")])

    def test_a_renumbered_thermal_zone_is_followed(self) -> None:
        name = "Renumbered zones"
        swap = """
            mv thermal/thermal_zone7/device/path thermal/swapped
            mv thermal/thermal_zone0/device/path thermal/thermal_zone7/device/path
            mv thermal/swapped thermal/thermal_zone0/device/path
        """
        with monitor(self.admin, name, self.sensors):
            before = observe(self.admin, name)["latest"]
            self.assertEqual(before["measurements"]["system_celsius"], 61.5)
            self.addCleanup(self.sensors.change, swap)
            self.sensors.change(swap)
            observe(self.admin, name, before["sequence"], lambda sample: sample.get("system_celsius") == 86)

    def test_denied_thermal_zone_missing_nvml_and_one_denied_counter(self) -> None:
        name = "Fallback"
        denied = "thermal/thermal_zone7/temp infiniband/mlx5_0/ports/1/counters/port_xmit_data"
        self.sensors.change(f"chmod 000 {denied}")
        self.addCleanup(self.sensors.change, f"chmod 644 {denied}")
        with monitor(self.admin, name, self.sensors):
            row = observe(self.admin, name, 1)
            values = row["latest"]["measurements"]
            self.assertNotIn("gpu_pct", values)
            self.assertNotIn("gpu_watts", values)
            self.assertNotIn("system_celsius", values)
            self.assertEqual(values["gpu_celsius"], 59.25)
            self.assertGreater(values["memory_total"], 0)
            network = paths(values)
            self.assertNotIn("tx_bps", network[FIRST])
            self.assertEqual(network[FIRST]["rx_bps"], 0)
            self.assertEqual(network[SECOND]["tx_bps"], 0)
            self.browser.visit("/sparks/" + row["id"])
            view = panel(self.browser, row["id"], 2)
            self.assertEqual(view["sensors"]["GPU-reported power"], "Unavailable")
            self.assertEqual(view["sensors"]["GPU temperature"], "59.25 °C")
            self.assertEqual(view["sensors"]["System temperature"], "Unavailable")
            self.assertIn("GiB", view["available"])

    def test_a_blocked_power_query_is_not_duplicated_and_late_results_are_discarded(self) -> None:
        name = "Slow power"
        with monitor(self.admin, name, self.sensors, gpu=True, slow=True) as agent:
            for item in hardware_reports(self.admin, name, 5):
                values = item["measurements"]
                if item["tick"] <= 4:
                    self.assertNotIn("gpu_watts", values)
                else:
                    self.assertEqual(values["gpu_watts"], 32.125)
                self.assertEqual(values["gpu_pct"], 75)
                self.assertEqual(values["system_celsius"], 61.5)
            events = docker("exec", agent.container, "ls", "/tmp").splitlines()
            self.assertIn("power-finished", events)
            self.assertNotIn("power-overlap", events)

    def restart_hub(self, now: int | None = None) -> None:
        self.hub.stop()
        self.hub.start(network=self.browser.container, now=now)

    def test_overview_and_detail_show_one_shared_pool_and_each_transport_with_units(self) -> None:
        now = int(time.time())
        self.restart_hub(now)
        self.addCleanup(self.restart_hub)
        identity = pair(self.hub, issue_code(self.admin, "Known counters"))
        generation = identity.session(self.hub)
        measurements = {
            "memory_available": 80 << 30, "memory_total": 128 << 30, "memory_stall_pct": 5.25,
            "gpu_pct": 0, "gpu_watts": 50.5, "gpu_celsius": 51, "system_celsius": 60.25,
            "network": [
                {"transport": "ethernet", "port": "en1", "rx_bps": 4 << 20, "tx_bps": 0},
                {"transport": "rdma", "port": "mlx5_0:1", "rx_bps": 4 << 20,
                 "tx_bps": 1 << 19, "link": "ACTIVE"},
            ],
        }
        identity.send(self.hub, report(generation, 1, measurements=measurements)).expect(204)
        for route in ("/", "/sparks/" + identity.id):
            self.browser.visit(route)
            view = panel(self.browser, identity.id)
            self.assertEqual(view["available"], "80 GiB")
            self.assertEqual(view["sensors"], {
                "Unified memory total": "128 GiB", "Memory stalls · 10 s": "5.25 %",
                "GPU activity": "0 %", "GPU-reported power": "50.5 W",
                "GPU temperature": "51 °C", "System temperature": "60.25 °C",
            })
            self.assertCountEqual(view["ports"], [
                {"name": "Ethernet en1", "link": None, "Receive": "4 MiB/s", "Send": "0 MiB/s"},
                {"name": "RDMA mlx5_0:1", "link": "ACTIVE", "Receive": "4 MiB/s", "Send": "0.5 MiB/s"},
            ])
        self.hub.set_time(now + 1)
        measurements["network"][0]["tx_bps"] = 1
        del measurements["network"][1]["rx_bps"]
        identity.send(self.hub, report(generation, 2, measurements=measurements)).expect(204)
        reset = panel(self.browser, identity.id, 2)
        ethernet = next(port for port in reset["ports"] if port["name"] == "Ethernet en1")
        self.assertEqual(ethernet["Send"], "<0.01 MiB/s")
        rdma = next(port for port in reset["ports"] if port["name"] == "RDMA mlx5_0:1")
        self.assertEqual(rdma["Receive"], "Gap")
        self.assertEqual(rdma["Send"], "0.5 MiB/s")


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
