import unittest
from itertools import takewhile

from agents import NativeAgent, report
from hardware import driver_text, hardware_reports, monitor, observe, ordered_reports, sensor_tree, verify_trial_limit
from history import HistoryCase
from hub import docker, installation, native_arch, wait_until
from overview import screen, selected, viewport
from web import Client

STORY = "STORY:HOST-02"
LISTED = {
    "580.95.05": 1, "580.126.09": 1, "580.142": 1,
    "580.159.03": 2, "580.173.02": 2, "580.178.04": 2, "580.196.07": 2, "580.196.11": 2,
}
UNLISTED = "580.205.01"
DIRECT = {"gpu_pct": 31, "gpu_watts": 44.25, "gpu_celsius": 54.5}
LIBRARY = {"gpu_pct": 75, "gpu_watts": 32.125, "gpu_celsius": 63}
WITHHELD = {"gpu_celsius": 59.25}


def driver(version: str, source: str, support: str) -> dict:
    return {"version": version, "source": source, "support": support}


def gpu(measurements: dict) -> dict:
    return {key: value for key, value in measurements.items() if key.startswith("gpu_")}


def loaded_library(agent: NativeAgent) -> bool:
    return docker("exec", agent.container, "sh", "-c", "test -e /tmp/nvml-loaded && echo yes || echo no") == "yes"


def mapped_page(agent: NativeAgent) -> bool:
    return "/sys/class/gb10" in docker("exec", agent.container, "cat", "/proc/1/maps")


class DriverSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.hub = cls.enterClassContext(installation(native_arch()))
        cls.hub.init()
        cls.hub.start()
        cls.addClassCleanup(cls.hub.stop)
        cls.admin = Client(cls.hub)
        cls.admin.sign_in()

    def setUp(self) -> None:
        self.sensors = self.enterContext(sensor_tree())

    def install(self, version: str) -> None:
        self.sensors.change(f"echo {version} > gb10-version")

    def test_every_listed_driver_reads_its_own_arrangement_without_the_library(self) -> None:
        for version, layout in LISTED.items():
            with self.subTest(version=version):
                self.install(version)
                with self.sensors.live_page(layout, 31, 44250, 54.5), \
                        monitor(self.admin, version, self.sensors, gpu=True) as agent:
                    current = observe(self.admin, version, ready=lambda m: gpu(m) == DIRECT)
                    for item in ordered_reports(current):
                        self.assertEqual(item["driver"], driver(version, "shared", "supported"))
                    self.assertFalse(loaded_library(agent))

    def test_an_unlisted_580_driver_settles_on_whichever_arrangement_fits(self) -> None:
        self.install(UNLISTED)
        for layout, size in ((1, 2600), (1, 2608), (2, 2608)):
            name = f"Arrangement {layout} in {size}"
            with self.subTest(name), self.sensors.live_page(layout, 31, 44250, 54.5, size=size), \
                    monitor(self.admin, name, self.sensors, gpu=True) as agent:
                current = observe(self.admin, name, ready=lambda m: gpu(m) == DIRECT)
                reports = ordered_reports(current)
                self.assertEqual(reports[0]["driver"], driver(UNLISTED, "none", "unverified"))
                self.assertEqual(reports[-1]["driver"], driver(UNLISTED, "shared", "unverified"))
                for item in reports:
                    if item["driver"]["source"] == "none":
                        self.assertEqual(gpu(item["measurements"]), WITHHELD)
                self.assertFalse(loaded_library(agent))
                self.assertTrue(mapped_page(agent))

    def reject(self, name: str) -> None:
        with monitor(self.admin, name, self.sensors, gpu=True) as agent:
            reports = hardware_reports(self.admin, name, 13, timeout=25)
            trying = driver(UNLISTED, "none", "unverified")
            trial = list(takewhile(lambda item: item["driver"] == trying, reports))
            self.assertGreaterEqual(len(trial), 9)
            self.assertLessEqual(len(trial), 11)
            for item in trial:
                self.assertEqual(gpu(item["measurements"]), WITHHELD)
            handover, *settled = reports[len(trial):]
            for item in (handover, *settled):
                self.assertEqual(item["driver"], driver(UNLISTED, "nvml", "unverified"))
            for item in settled:
                self.assertEqual(gpu(item["measurements"]), LIBRARY)
            values = gpu(handover["measurements"])
            self.assertEqual(values["gpu_pct"], LIBRARY["gpu_pct"])
            self.assertIn(values["gpu_celsius"], (LIBRARY["gpu_celsius"], WITHHELD["gpu_celsius"]))
            for key, value in values.items():
                self.assertIn(value, (LIBRARY[key], WITHHELD.get(key)))
            self.assertTrue(loaded_library(agent))
            self.assertFalse(mapped_page(agent))

    def check_library_fallback(self, name: str, expected: dict, *, modules: bool = False) -> None:
        with monitor(self.admin, name, self.sensors, gpu=True, modules=modules) as agent:
            for item in hardware_reports(self.admin, name, 3):
                self.assertEqual(item["driver"], expected)
                self.assertEqual(gpu(item["measurements"]), LIBRARY)
            self.assertTrue(loaded_library(agent))
            self.assertFalse(mapped_page(agent))

    def test_a_frozen_page_never_passes_the_trial(self) -> None:
        self.install(UNLISTED)
        self.sensors.gpu_sample(10**15, 31, 44250, 54.5)
        self.reject("Frozen page")

    def test_a_page_that_fits_neither_arrangement_hands_over_to_the_library(self) -> None:
        self.install(UNLISTED)
        with self.sensors.live_page(2, 31, 44250, 54.5, power_lag=20):
            self.reject("Distant power stamp")
        with self.sensors.live_page(1, 131, 44250, 54.5):
            self.reject("Impossible activity")
        self.sensors.gpu_sample(10**15, 31, 44250, 54.5)
        self.sensors.change("chmod 000 gb10")
        self.check_library_fallback("Unreadable page", driver(UNLISTED, "nvml", "unverified"))

    def test_the_trial_accepts_a_page_before_its_limit_and_refuses_it_at_the_limit(self) -> None:
        self.assertEqual(verify_trial_limit(self.sensors), [
            "a_page_that_fits_just_before_the_limit_is_used",
            "a_page_that_fits_at_the_limit_is_refused",
            "a_frozen_page_is_refused_at_the_limit",
        ])

    def test_another_branch_uses_the_library_and_never_opens_the_page(self) -> None:
        self.install("595.84")
        with self.sensors.live_page(2, 31, 44250, 54.5), \
                monitor(self.admin, "Branch 595", self.sensors, gpu=True) as agent:
            for item in hardware_reports(self.admin, "Branch 595", 3):
                self.assertEqual(item["driver"], driver("595.84", "nvml", "unsupported"))
                self.assertEqual(gpu(item["measurements"]), LIBRARY)
            self.assertFalse(mapped_page(agent))

    def test_installed_module_and_product_decide_support_and_a_refused_page_falls_back(self) -> None:
        self.sensors.change("mkdir -p dmi/id && echo Workstation > dmi/id/product_name")
        with monitor(self.admin, "No driver", self.sensors, gpu=True, modules=True):
            for item in hardware_reports(self.admin, "No driver", 3):
                self.assertNotIn("driver", item)
        self.sensors.change("mkdir nvidia && echo 580.196.11 > nvidia/version")
        for product, version, expected in (
            ("Workstation", "580.196.11", driver("580.196.11", "nvml", "other")),
            ("NVIDIA_DGX_Spark", "580.196.11", driver("580.196.11", "nvml", "supported")),
            ("NVIDIA_DGX_Spark", UNLISTED, driver(UNLISTED, "nvml", "unverified")),
        ):
            name = f"{product} {version}"
            with self.subTest(name):
                self.sensors.change(f"echo {product} > dmi/id/product_name; echo {version} > nvidia/version")
                self.check_library_fallback(name, expected, modules=True)
        with monitor(self.admin, "No library", self.sensors, modules=True):
            for item in hardware_reports(self.admin, "No library", 3):
                self.assertEqual(item["driver"], driver(UNLISTED, "none", "unverified"))
                self.assertEqual(gpu(item["measurements"]), WITHHELD)


class DriverDisplay(HistoryCase):
    with_browser = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.browser.sign_in(cls.hub)

    def test_live_and_selected_seconds_show_the_driver_that_was_read_then(self) -> None:
        readings = [
            (driver("580.178.04", "shared", "supported"), "Driver 580.178.04 · read directly from the driver"),
            (driver(UNLISTED, "none", "unverified"),
             "Driver 580.205.01 · not yet verified · GPU activity and power not available"),
            (driver(UNLISTED, "nvml", "unverified"),
             "Driver 580.205.01 · not yet verified · read through NVIDIA's management library"),
            (driver("595.84", "nvml", "unsupported"),
             "Driver 595.84 · unsupported driver · read through NVIDIA's management library"),
            (driver("580.196.11", "nvml", "other"),
             "Driver 580.196.11 · read through NVIDIA's management library"),
            (None, ""),
        ]
        pages = (("", "/"), (self.agent.id, "/sparks/" + self.agent.id))
        first = self.start // 1000
        for index, (reading, text) in enumerate(readings):
            sample = report(self.generation, index + 1, measurements={"gpu_pct": 40})
            if reading:
                sample["driver"] = reading
            self.sender.send(self.start + index * 1000, self.agent, sample)
            for _, path in pages:
                self.browser.visit(path)
                wait_until(lambda: screen(self.browser)["latest"] == first + index, "Waiting for the live second")
                self.assertEqual(driver_text(self.browser, self.agent.id), text)
        boot = self.viewer.snapshot(self.start + (len(readings) - 1) * 1000)["boot"]
        for width in (320, 1376):
            viewport(self.browser, width)
            for agent, path in pages:
                for index, (_, text) in enumerate(readings):
                    with self.subTest(width=width, path=path, second=index):
                        key = f"{boot}.{first + index}"
                        self.browser.visit(f"{path}?at={key}")
                        selected(self.browser, key, width, agent)
                        self.assertEqual(driver_text(self.browser, self.agent.id), text)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
