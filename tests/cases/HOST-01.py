import time
import unittest

from agents import issue_code, pair, report
from chromium import dashboard
from hardware import monitor, observe, panel, paths, sensor_tree
from hub import installation, native_arch
from web import Client

STORY = "STORY:HOST-01"
ETHERNET = ("ethernet", "en1")
FIRST = ("rdma", "mlx5_0:1")
SECOND = ("rdma", "mlx5_0:2")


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
        self.sensors.gpu_sample(10, 90, 90000, 50)
        name = "Shared GPU readings"
        with monitor(self.admin, name, self.sensors, gpu=True):
            first = observe(self.admin, name)["latest"]
            self.assertNotIn("gpu_pct", first["measurements"])
            self.assertNotIn("gpu_watts", first["measurements"])
            self.sensors.gpu_sample(20, 0, 12345, 54.5)
            current = observe(self.admin, name, first["sequence"],
                              lambda m: m.get("gpu_pct") == 0)["latest"]
            self.assertEqual(current["measurements"]["gpu_watts"], 12.345)
            self.assertEqual(current["measurements"]["gpu_celsius"], 54.5)
            self.sensors.gpu_sample(30, 101, 19300, 62)
            partial = observe(self.admin, name, current["sequence"],
                              lambda m: m.get("gpu_watts") == 19.3)["latest"]
            self.assertNotIn("gpu_pct", partial["measurements"])
            stale = observe(self.admin, name, partial["sequence"],
                            lambda m: "gpu_watts" not in m)["latest"]
            self.assertEqual(stale["measurements"]["gpu_celsius"], 59.25)
            self.assertIn("memory_available", stale["measurements"])
            self.sensors.gpu_sample(40, 84, 44250, 66)
            restored = observe(self.admin, name, stale["sequence"],
                               lambda m: m.get("gpu_pct") == 84)["latest"]
            self.assertEqual(restored["measurements"]["gpu_watts"], 44.25)

    def test_native_driver_first_sample_transfer_and_independent_reset(self) -> None:
        name = "Compute"
        with monitor(self.admin, name, self.sensors, gpu=True):
            first = observe(self.admin, name)["latest"]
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
            second = observe(self.admin, name, 1)["latest"]
            self.assertEqual(paths(second["measurements"])[FIRST]["rx_bps"], 0)
            self.sensors.change("""
                echo 3145728 > infiniband/mlx5_0/ports/1/counters/port_rcv_data
                echo 12582912 > net/en1/statistics/rx_bytes
            """)
            transfer = observe(self.admin, name, second["sequence"],
                               lambda sample: paths(sample)[FIRST].get("rx_bps", 0) > 0)["latest"]
            results = paths(transfer["measurements"])
            for key in (ETHERNET, FIRST):
                self.assertAlmostEqual(results[key]["rx_bps"], 4 << 20, delta=0.25 * (4 << 20))
                self.assertEqual(results[key]["tx_bps"], 0)
            self.assertEqual(results[SECOND]["rx_bps"], 0)
            self.sensors.change("echo 2 > infiniband/mlx5_0/ports/1/counters/port_rcv_data")
            reset = observe(self.admin, name, transfer["sequence"],
                            lambda sample: "rx_bps" not in paths(sample)[FIRST])["latest"]
            results = paths(reset["measurements"])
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
        with monitor(self.admin, name, self.sensors, gpu=True, slow=True):
            for sequence in (1, 2, 3):
                latest = observe(self.admin, name, sequence - 1)["latest"]
                self.assertEqual(latest["tick"], sequence)
                self.assertNotIn("gpu_watts", latest["measurements"])
                self.assertEqual(latest["measurements"]["gpu_pct"], 75)
                self.assertEqual(latest["measurements"]["system_celsius"], 61.5)
            fresh = observe(self.admin, name, 3)["latest"]["measurements"]
            self.assertEqual(fresh["gpu_watts"], 32.125)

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
