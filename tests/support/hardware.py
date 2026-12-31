import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from agents import NativeAgent, issue_code, native_agent, snapshot
from chromium import Browser
from history import row
from hub import docker, wait_until
from web import Client

NVML_DRIVER = r"""
#define _GNU_SOURCE
#include <fcntl.h>
#include <semaphore.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static int device;
static unsigned activity_samples;
static sem_t fourth_sample;

__attribute__((constructor)) static void loaded(void) {
    close(open("/tmp/nvml-loaded", O_CREAT | O_WRONLY, 0600));
}

typedef struct { unsigned gpu, memory; } utilization;

int nvmlInit_v2(void) {
    return getenv("SLOW_POWER") ? sem_init(&fourth_sample, 0, 0) : 0;
}

int nvmlDeviceGetHandleByIndex_v2(unsigned index, void **handle) {
    if (index != 0) return 6;
    *handle = &device;
    return 0;
}

int nvmlDeviceGetUtilizationRates(void *handle, utilization *rates) {
    if (getenv("SLOW_POWER") && ++activity_samples == 4) sem_post(&fourth_sample);
    rates->gpu = 75;
    rates->memory = 99;
    return handle != &device;
}

int nvmlDeviceGetPowerUsage(void *handle, unsigned *value) {
    *value = 32125;
    if (getenv("SLOW_POWER")) {
        int fd = open("/tmp/measuring", O_CREAT | O_EXCL | O_WRONLY, 0600);
        if (fd >= 0) {
            close(fd);
            nanosleep(&(struct timespec){.tv_sec = 2, .tv_nsec = 700000000}, NULL);
            struct timespec deadline;
            clock_gettime(CLOCK_MONOTONIC, &deadline);
            deadline.tv_sec += 10;
            if (sem_clockwait(&fourth_sample, CLOCK_MONOTONIC, &deadline)) return 1;
            *value = 99000;
            close(open("/tmp/power-finished", O_CREAT | O_WRONLY, 0600));
        } else if (access("/tmp/power-finished", F_OK)) {
            close(open("/tmp/power-overlap", O_CREAT | O_WRONLY, 0600));
        }
    }
    return handle != &device;
}

int nvmlDeviceGetTemperature(void *handle, unsigned sensor, unsigned *value) {
    *value = 63;
    return handle != &device || sensor != 0;
}
"""

SYSFS = r"""
set -eu
cd /fixture
mkdir -p net/en1/statistics net/lo/statistics
echo 1 > net/en1/type
echo 7 > net/en1/ifindex
echo 772 > net/lo/type
echo 1 > net/lo/ifindex
echo 8388608 > net/en1/statistics/rx_bytes
echo 4194304 > net/en1/statistics/tx_bytes
for zone in 0 2 7; do mkdir -p thermal/thermal_zone$zone/device; done
echo 'TBOARD' > thermal/thermal_zone0/device/path
echo 86000 > thermal/thermal_zone0/temp
echo '\_SB_.TGPU' > thermal/thermal_zone2/device/path
echo 59250 > thermal/thermal_zone2/temp
echo '\_SB_.TSOC' > thermal/thermal_zone7/device/path
echo 61500 > thermal/thermal_zone7/temp
for port in 1 2; do
    base=infiniband/mlx5_0/ports/$port
    mkdir -p "$base/counters"
    echo 2097152 > "$base/counters/port_rcv_data"
    echo 1048576 > "$base/counters/port_xmit_data"
done
echo '4: ACTIVE' > infiniband/mlx5_0/ports/1/state
echo '1: DOWN' > infiniband/mlx5_0/ports/2/state
"""

LAYOUTS = {1: (2600, 2416), 2: (2608, 2424)}

GPU_SAMPLE = """
import json
import os
import struct
import sys

def gpu_sample(stamp, busy, watts, celsius):
    with open("gb10", "a+b") as output:
        output.truncate(2608)
    with open("gb10", "r+b", buffering=0) as output:
        for offset, value in ((1976, busy), (2296, int(celsius * 256)), (2424, watts)):
            os.pwrite(output.fileno(), struct.pack("<QI", stamp, value), offset)
"""

SAMPLED_COUNTERS = GPU_SAMPLE + """
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

counters, pages = json.loads(sys.argv[1])

def supply(path, values):
    for tick, value in enumerate(values, 1):
        with path.open("wb", buffering=0) as response:
            if str(tick) in pages:
                gpu_sample(tick, *pages[str(tick)])
            path.unlink()
            if tick < len(values):
                os.mkfifo(path)
            else:
                path.write_text(str(value))
            response.write(str(value).encode())

for name in counters:
    os.rename(name, name + ".saved")
    os.mkfifo(name)
with ThreadPoolExecutor() as workers:
    tasks = [workers.submit(supply, Path(name), values) for name, values in counters.items()]
    print("ready", flush=True)
    for task in tasks:
        task.result()
"""

LIVE_PAGE = """
import os
import struct
import sys
import time
size, power, lag, busy, watts, temperature = map(int, sys.argv[1:])
page = os.open("gb10", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
os.ftruncate(page, size)
while True:
    now = time.monotonic_ns()
    for offset, stamp, value in ((1976, now, busy), (2296, now, temperature), (power, now - lag, watts)):
        os.pwrite(page, struct.pack("<QI", stamp, value), offset)
    print("written", flush=True)
    time.sleep(0.2)
"""

PANEL = """
const card = document.querySelector('article[data-agent="' + arguments[0] + '"]')
const agent = window.cendele.snapshot?.agents.find(row => row.id === arguments[0])
if (!agent?.latest || !card?.querySelector("[data-network]")) return null
const network = card.querySelector("[data-network]")
if (!network.getClientRects().length) return null
const text = element => element.innerText.trim()
const values = element => Object.fromEntries([...element.querySelectorAll("dt")]
    .map(label => [text(label), text(label.nextElementSibling)]))
return {
    available: text(card.querySelector("[data-memory]")),
    sensors: values(card.querySelector("[data-hardware-field]").closest("dl")),
    ports: [...card.querySelectorAll("[data-network-port]")].map(port => ({
        name: text(port.querySelector("[data-network-name]")),
        link: port.querySelector('[data-network-field="link"]')?.innerText ?? null,
        ...values(port)
    })),
    measurements: agent.latest.measurements,
    tick: agent.latest.tick
}
"""


@dataclass(frozen=True)
class Sensors:
    volume: str
    builder: str

    def change(self, script: str) -> None:
        docker("run", "--rm", "--network", "none", "-v", f"{self.volume}:/fixture",
               "-w", "/fixture", self.builder, "sh", "-ec", script)

    @contextmanager
    def sampled_counters(self, counters: dict[str, list[int]], *,
                         pages: dict[int, tuple[int, int, float]] | None = None) -> Iterator[None]:
        writer = docker("run", "-d", "--network", "none", "-v", f"{self.volume}:/fixture",
                        "-w", "/fixture", self.builder, "python3", "-c", SAMPLED_COUNTERS,
                        json.dumps((counters, pages or {})))
        try:
            wait_until(lambda: "ready" in docker("logs", writer), "Waiting for scripted hardware counters")
            yield
            wait_until(lambda: docker("inspect", "-f", "{{.State.Status}}", writer) == "exited",
                       "Waiting for agent to read every scripted counter")
            if docker("inspect", "-f", "{{.State.ExitCode}}", writer) != "0":
                raise AssertionError(f"Agent did not read every scripted counter: {docker('logs', writer)}")
        finally:
            docker("rm", "-fv", writer)
            self.change("\n".join(f"if test -f {path}.saved; then mv {path}.saved {path}; fi" for path in counters))

    def gpu_sample(self, timestamp: int, busy: int, milliwatts: int, celsius: float) -> None:
        writer = GPU_SAMPLE + "gpu_sample(*json.loads(sys.argv[1]))"
        docker("run", "--rm", "--network", "none", "-v", f"{self.volume}:/fixture",
               "-w", "/fixture", self.builder, "python3", "-c", writer,
               json.dumps((timestamp, busy, milliwatts, celsius)))

    @contextmanager
    def live_page(self, layout: int, busy: int, milliwatts: int, celsius: float, *,
                  size: int = 0, power_lag: int = 0) -> Iterator[None]:
        fitted, power = LAYOUTS[layout]
        self.change("rm -f gb10")
        writer = docker("run", "-d", "--network", "none", "-v", f"{self.volume}:/fixture",
                        "-w", "/fixture", self.builder, "python3", "-c", LIVE_PAGE, str(size or fitted),
                        str(power), str(power_lag * 10**9), str(busy), str(milliwatts), str(int(celsius * 256)))
        try:
            wait_until(lambda: "written" in docker("logs", writer), "Waiting for the GPU telemetry page")
            yield
        finally:
            docker("rm", "-fv", writer)
            self.change("rm -f gb10")


def verify_trial_limit(sensors: Sensors) -> list[str]:
    root = Path(__file__).resolve().parents[2]
    compiler = docker("build", "--quiet", "--target", "driver-headers", "-f", "deploy/hub/Dockerfile", ".")
    headers = " ".join(f"-I/driver{path}" for path in (
        "", "/src/common/sdk/nvidia/inc", "/src/common/inc", "/src/nvidia/arch/nvalloc/unix/include"))
    return docker(
        "run", "--rm", "--network", "none",
        "-v", f"{sensors.volume}:/fixture", "-v", f"{sensors.volume}:/sys/class:ro",
        "-v", f"{root / 'src/hardware/native'}:/native:ro", "-v", f"{root / 'tests/native/hardware'}:/cases:ro",
        compiler, "sh", "-ec",
        f"clang -Wall -Wextra -Werror -DCENDELE_GB10 -DCENDELE_TESTING -I/native {headers} "
        "/native/gb10.c /cases/trial.c -o /tmp/trial && /tmp/trial",
    ).splitlines()


@contextmanager
def sensor_tree() -> Iterator[Sensors]:
    builder = docker("build", "--quiet", "--target", "toolchain", "-f", "deploy/hub/Dockerfile", ".")
    sensors = Sensors(docker("volume", "create"), builder)
    try:
        sensors.change(SYSFS)
        docker("run", "--rm", "-i", "--network", "none", "-v", f"{sensors.volume}:/fixture",
               builder, "clang", "-shared", "-fPIC", "-o", "/fixture/libnvidia-ml.so.1",
               "-x", "c", "-", stdin=NVML_DRIVER)
        yield sensors
    finally:
        docker("volume", "rm", sensors.volume)


@contextmanager
def monitor(admin: Client, name: str, sensors: Sensors | None = None, *,
            gpu: bool = False, slow: bool = False, modules: bool = False) -> Iterator[NativeAgent]:
    with native_agent(admin.hub.network) as agent:
        agent.pair(issue_code(admin, name), admin.hub.issuer_digest())
        if sensors:
            agent.options.extend(["-v", f"{sensors.volume}:/sys/class:ro"])
        if sensors and modules:
            agent.options.extend(["-v", f"{sensors.volume}:/sys/module:ro"])
        if gpu:
            agent.options.extend(["-e", "LD_LIBRARY_PATH=/sys/class"])
        if slow:
            agent.options.extend(["-e", "SLOW_POWER=1"])
        agent.start()
        yield agent


def ordered_reports(agent: dict) -> list[dict]:
    reports = [point["observation"] for point in agent["points"]]
    for expected, item in enumerate(reports, 1):
        if item["sequence"] != expected or item["tick"] != expected:
            raise AssertionError(f"{agent['name']} expected report {expected}, "
                                 f"got sequence {item['sequence']} at tick {item['tick']}")
    latest = agent["latest"]
    if latest and (latest["sequence"] != len(reports) or latest["tick"] != len(reports)):
        raise AssertionError(f"{agent['name']} expected report {latest['sequence']} in history, found {len(reports)}")
    return reports


def hardware_reports(admin: Client, name: str, minimum: int, timeout: int = 15) -> list[dict]:
    reports = []

    def received() -> bool:
        nonlocal reports
        reports = ordered_reports(row(snapshot(admin), name))
        return len(reports) >= minimum

    wait_until(received, f"Waiting for {minimum} reports from {name}", timeout)
    return reports


def observe(admin: Client, name: str, after: int = 0,
            ready: Callable[[dict], bool] | None = None, timeout: int = 15) -> dict:
    found = {}

    def reported() -> bool:
        for row in snapshot(admin)["agents"]:
            current = row["latest"]
            if row["name"] != name or not current or current["sequence"] <= after:
                continue
            if ready is None or ready(current["measurements"]):
                found.update(row)
                return True
        return False

    wait_until(reported, f"Waiting for {name} to report hardware", timeout)
    return found


def agent_memory_text(browser: Browser, identity: str) -> str:
    return browser.script("""
        const card = document.querySelector('article[data-agent="' + arguments[0] + '"]')
        const target = card.querySelector('[data-hardware-field="agent_memory"]')
        return target.getClientRects().length ? target.closest("div").innerText.replace(/\\s+/g, " ").trim() : ""
    """, identity)


def resident_bytes(agent: NativeAgent) -> int:
    status = docker("exec", agent.container, "cat", "/proc/1/status")
    line, = [line for line in status.splitlines() if line.startswith("VmRSS:")]
    return int(line.split()[1]) * 1024


def driver_text(browser: Browser, identity: str) -> str:
    return browser.script("""
        const target = document.querySelector('article[data-agent="' + arguments[0] + '"] [data-gpu-driver]')
        return target.getClientRects().length ? target.innerText.trim() : ""
    """, identity)


def panel(browser: Browser, identity: str, minimum_tick: int = 1) -> dict:
    state = {}

    def visible() -> bool:
        disclosure = f'.spark-card[data-agent="{identity}"] details:not([open]) > summary'
        if browser.script("return !!document.querySelector(arguments[0])", disclosure):
            browser.click(disclosure)
        displayed = browser.script(PANEL, identity)
        if not displayed or displayed["tick"] < minimum_tick or not displayed["ports"]:
            return False
        state.update(displayed)
        return True

    wait_until(visible, "Waiting for hardware in the selected Spark card")
    return state


def paths(measurements: dict) -> dict:
    entries = measurements["network"]
    result = {(item["transport"], item["port"]): item for item in entries}
    if len(result) != len(entries):
        raise AssertionError("A network interface was counted twice")
    return result
