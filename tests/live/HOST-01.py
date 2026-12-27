import csv
from contextlib import ExitStack
from pathlib import Path

from agents import NativeAgent
from chromium import Browser, dashboard
from hardware import monitor, observe, panel, sensor_tree
from hub import docker, installation, native_arch
from web import Client

STORY = "STORY:HOST-01"
OUTPUT = Path(".artifacts/HOST-01")

REFERENCE = """
awk '{print "uptime", $1}' /proc/uptime
awk '/^(MemTotal|MemAvailable):/ {print $1, $2}' /proc/meminfo
if test -r /proc/pressure/memory; then
    awk '/^some / {split($2, value, "="); print "pressure", value[2]}' /proc/pressure/memory
fi
for interface in /sys/class/net/*; do
    test "$(cat "$interface/type")" = 1 || continue
    for direction in rx tx; do
        echo "${interface##*/}-$direction" "$(cat "$interface/statistics/${direction}_bytes")"
    done
done
"""


def reference(agent: NativeAgent) -> dict[str, float]:
    raw = docker("exec", agent.container, "sh", "-ec", REFERENCE)
    return {key: float(value) for key, value in (line.split() for line in raw.splitlines())}


def verify_display(actual: str, expected: float, unit: str) -> None:
    number, _, suffix = actual.partition(" ")
    if suffix != unit or abs(float(number.replace(",", "")) - expected) > 0.0051:
        raise AssertionError(f"Expected {expected} {unit}, saw {actual}")


def compare(browser: Browser, agent: NativeAgent, identity: str, name: str) -> list[list]:
    browser.click(f'a[href="/sparks/{identity}"]')
    initial = panel(browser, identity)
    before = reference(agent)
    current = panel(browser, identity, initial["tick"] + 2)
    after = reference(agent)
    elapsed = after["uptime"] - before["uptime"]
    if elapsed <= 0 or not browser.visible(name):
        raise AssertionError("Expected two independent samples on the selected Spark")
    browser.screenshot(OUTPUT / f"{name}.png")
    browser.visit()
    sensors = current["sensors"]
    values = current["measurements"]
    total = sensors["Unified memory total"]
    available = current["available"]
    verify_display(total, after["MemTotal:"] / 2**20, "GiB")
    verify_display(available, values["memory_available"] / 2**30, "GiB")
    rows = [
        ["Unified memory total", f'{after["MemTotal:"] / 2**20:.3f} GiB', total],
        ["Available memory", f'{after["MemAvailable:"] / 2**20:.3f} GiB', available],
    ]
    pressure = sensors["Memory stalls · 10 s"]
    if "pressure" in after:
        verify_display(pressure, values["memory_stall_pct"], "%")
        rows.append(["Memory stalls", f'{after["pressure"]} %', pressure])
    elif pressure != "Unavailable":
        raise AssertionError("Missing pressure should be unavailable")
    ports = {port["name"]: port for port in current["ports"]}
    for key in after:
        if not key.endswith("-rx"):
            continue
        interface = key[:-3]
        port = ports[f"Ethernet {interface}"]
        for direction, label in (("rx", "Receive"), ("tx", "Send")):
            counter = f"{interface}-{direction}"
            rate = (after[counter] - before[counter]) / elapsed / 2**20
            if name != "Linux":
                verify_display(port[label], rate, "MiB/s")
            rows.append([f"Ethernet {interface} {label}", f"{rate:.5f} MiB/s", port[label]])
    if name != "Linux":
        for index, state in ((1, "ACTIVE"), (2, "DOWN")):
            label = f"RDMA mlx5_0:{index}"
            port = ports[label]
            if port["link"] != state:
                raise AssertionError(f"Unexpected {label} link state")
            rows.append([label, state, port["link"]])
            for direction in ("Receive", "Send"):
                verify_display(port[direction], 0, "MiB/s")
                rows.append([f"{label} {direction}", "0 MiB/s", port[direction]])
    expected = {
        "GPU activity": "75 %" if name == "Driver" else "Unavailable",
        "GPU-reported power": "32.13 W" if name == "Driver" else "Unavailable",
        "GPU temperature": {"Driver": "63 °C", "Fallback": "59.25 °C", "Linux": "Unavailable"}[name],
        "System temperature": "Unavailable" if name == "Linux" else "61.5 °C",
    }
    for field, value in expected.items():
        if sensors[field] != value:
            raise AssertionError(f"{field} on {name} expected {value}, saw {sensors[field]}")
        rows.append([field, value, sensors[field]])
    return [[name, current["tick"], f"{elapsed:.2f}", *row] for row in rows]


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, sensor_tree() as sensors, ExitStack() as stack:
            admin = Client(hub)
            admin.sign_in()
            agents = {
                "Linux": stack.enter_context(monitor(admin, "Linux")),
                "Driver": stack.enter_context(monitor(admin, "Driver", sensors, gpu=True)),
                "Fallback": stack.enter_context(monitor(admin, "Fallback", sensors)),
            }
            identities = {name: observe(admin, name, 1)["id"] for name in agents}
            browser.sign_in(hub)
            for identity in identities.values():
                panel(browser, identity, 2)
            browser.screenshot(OUTPUT / "overview.png")
            rows = []
            for name, agent in agents.items():
                rows.extend(compare(browser, agent, identities[name], name))
            with (OUTPUT / "comparison.csv").open("w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(("Machine", "Source tick", "Reference interval s", "Reading",
                                 "Independent Linux or fixture value", "Dashboard"))
                writer.writerows(rows)
            browser.record(
                hub, OUTPUT, story=STORY, readings=len(rows), comparison="comparison.csv",
                agent_image=docker("image", "inspect", "-f", "{{.Id}}", agents["Linux"].image),
                inputs={
                    "all": "Native agents on one Docker VM, real /proc/meminfo and /proc/pressure/memory.",
                    "Linux": "Real /sys/class/net, no GPU driver or Spark thermal zones.",
                    "Driver": "Isolated sysfs tree and test NVML library. No GPU hardware.",
                    "Fallback": "Isolated sysfs tree, no NVML library, named GPU thermal zone.",
                },
                reference="Linux counters bracket the browser update. Available memory and traffic "
                          "vary across the independent sampling intervals. Fixture values are fixed.",
                pending="Three physical GB10 comparisons, actual driver and RDMA support and permissions.",
            )


if __name__ == "__main__":
    main()
