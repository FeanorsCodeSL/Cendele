from contextlib import ExitStack
from pathlib import Path

from agents import NativeAgent, native_agent, readings
from chromium import Browser, dashboard
from hub import Hub, docker, installation, native_arch, wait_until

STORY = "STORY:PAIR-01"
OUTPUT = Path(".artifacts/PAIR-01")
NAMES = ["Local Hub", "Compute North", "Compute South"]


def add_spark(browser: Browser, hub: Hub, name: str) -> str:
    browser.visit()
    browser.click('a[href="/sparks/new"]')
    field = browser.element('input[name="name"]:not([type="hidden"])')
    browser.command(field + "/value", {"text": name + "\ue007"})
    code = browser.script("return document.querySelector('#pair-code').innerText.trim()")
    fingerprint = browser.script("return document.querySelector('#fingerprint').innerText.trim()")
    if not code or fingerprint != hub.issuer_digest():
        raise AssertionError("Expected a visible code and the console issuer fingerprint")
    return code


def check_replaced_hub(hub: Hub, browser: Browser, agent: NativeAgent) -> None:
    hub.stop()
    with installation(hub.arch) as other:
        other.init()
        other.start(network=browser.container)
        if other.issuer_digest() == hub.issuer_digest():
            raise AssertionError("Expected a new identity for the replacement Hub")
        agent.start()
        try:
            wait_until(lambda: "Hub identity verification failed" in agent.logs(),
                       "Waiting for the paired agent to reject the replacement Hub")
        finally:
            agent.stop()


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, ExitStack() as stack:
            browser.sign_in(hub)
            agents = [stack.enter_context(native_agent(hub.network)) for _ in NAMES]
            codes = []
            for name, agent in zip(NAMES, agents):
                code = add_spark(browser, hub, name)
                if code in codes:
                    raise AssertionError("Two agents were assigned the same code")
                codes.append(code)
                browser.visit()
                wait_until(lambda: browser.script("return window.cendele?.connected === true"),
                           "Opening the roster before pairing")
                if browser.visible(name):
                    raise AssertionError("A pending code already appears as a paired Spark")
                agent.pair(code, hub.issuer_digest())
                agent.start()
                wait_until(lambda: browser.visible(name), "Showing the newly paired Spark without manual refresh")
            with native_agent(hub.network) as replay:
                output = replay.pair(codes[0], hub.issuer_digest(), reject=True)
                if "already used" not in output:
                    raise AssertionError("Expected rejection of the previously used pairing code")

            def snapshot() -> dict:
                return browser.script("return fetch('/api/v1/snapshot').then(r => r.json())")

            browser.visit()
            before = readings(snapshot, NAMES)
            agents[0].stop()
            previous_leaf = hub.leaf_digest()
            renewed_leaf = hub.renew()
            agents[0].start()
            after = readings(snapshot, NAMES, before, restarted=NAMES[0])
            browser.visit()
            visible = browser.script("return document.body.innerText")
            if not all(name in visible for name in NAMES) or visible.count("GiB") < len(NAMES):
                raise AssertionError("Expected all three names with memory readings after renewal")
            if any(code in visible for code in codes):
                raise AssertionError("The dashboard exposed a pairing code")
            browser.screenshot(OUTPUT / "roster.png")
            browser.click(f'a[href="/sparks/{after[NAMES[0]]["id"]}"]')
            if not browser.visible(NAMES[0]) or not browser.visible("GiB"):
                raise AssertionError("Expected the selected Spark detail and available memory")
            for agent in agents:
                agent.stop()
            check_replaced_hub(hub, browser, agents[0])
            roster = [
                {
                    "name": name,
                    "sequence_before": before[name]["latest"]["sequence"],
                    "sequence_after": after[name]["latest"]["sequence"],
                    "available_bytes": after[name]["latest"]["measurements"]["memory_available"],
                    "total_bytes": after[name]["latest"]["measurements"]["memory_total"],
                }
                for name in NAMES
            ]
            browser.record(
                hub, OUTPUT, story=STORY, roster=roster, restarted=NAMES[0], same_identities=True,
                rejected_replay=True, rejected_replacement_issuer=True,
                previous_leaf_sha256=previous_leaf, renewed_leaf_sha256=renewed_leaf,
                agent_image=docker("image", "inspect", "-f", "{{.Id}}", agents[0].image),
                inputs="Three native agents sharing the disposable Hub network and Linux VM memory",
            )


if __name__ == "__main__":
    main()
