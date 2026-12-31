from agents import issue_code, native_agent, snapshot
from chromium import Browser, dashboard
from discovery import HOST, OUTPUT, PRIMARY, local_service, primary
from hub import docker, installation, native_arch, wait_until
from web import Client

STORY = "STORY:FIND-01"


def capture(browser: Browser, label: str, file: str, previous: int = 0) -> dict:
    sample = {}

    def service_visible() -> bool:
        reading = browser.script("""
            const panel = document.querySelector("[data-discovery]")
            const sample = window.cendele.snapshot?.agents[0]?.latest
            return panel && !panel.hidden && panel.innerText.includes(arguments[0])
                && sample?.sequence > arguments[1] && sample.measurements.memory_available != null
                && document.body.innerText.includes("GiB") ? sample : null
        """, label, previous)
        if not reading or not primary(reading):
            return False
        sample.update(reading)
        return True

    wait_until(service_visible, "Waiting for " + label + " with fresh hardware")
    service = primary(sample)
    browser.screenshot(OUTPUT / file)
    return {
        "sequence": sample["sequence"],
        "generation": service["generation"],
        "available_bytes": sample["measurements"]["memory_available"],
        "names": service["names"],
        "service_available": service["available"],
        "missing_seconds": service.get("missing_seconds"),
    }


def removed(browser: Browser) -> dict:
    sample = {}

    def clear() -> bool:
        reading = browser.script("""
            const latest = window.cendele.snapshot?.agents[0]?.latest
            if (!latest?.stopped?.includes(arguments[0]) || !latest.measurements.memory_available) return null
            if (document.querySelector("[data-discovery] li, [data-inference-service]")) return null
            return latest
        """, PRIMARY)
        if not reading or primary(reading):
            return False
        sample.update(reading)
        return True

    wait_until(clear, "Removing the last stopped service while hardware continues", timeout=60)
    browser.screenshot(OUTPUT / "removed.png")
    return {"sequence": sample["sequence"], "stopped": sample["stopped"],
            "available_bytes": sample["measurements"]["memory_available"]}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser, local_service(hub) as source, native_agent(hub.network) as agent:
            admin = Client(hub)
            admin.sign_in()
            agent.pair(issue_code(admin, HOST), hub.issuer_digest())
            source.change("Atlas", "Atlas-chat")
            agent.start()
            browser.sign_in(hub)
            browser.visit("/sparks/" + snapshot(admin)["agents"][0]["id"])
            first = capture(browser, "Atlas-chat", "discovery.png")
            source.change("Birch", "Birch-text")
            second = capture(browser, "Birch-text", "replacement.png", first["sequence"])
            if first["names"] != ["Atlas", "Atlas-chat"] or second["names"] != ["Birch", "Birch-text"]:
                raise AssertionError("Expected a complete replacement on the same host")
            if browser.visible("Atlas") or browser.visible("private"):
                raise AssertionError("Stale or unsafe inventory remained visible")
            source.stop()
            stopped = capture(browser, "Service unavailable", "service-warning.png", second["sequence"])
            if stopped["service_available"] or stopped["names"] or stopped["missing_seconds"] < 3:
                raise AssertionError("The withdrawal did not stop advertising a current model")
            absent = removed(browser)
            with local_service(hub):
                returned = capture(browser, "Original", "returned.png", absent["sequence"])
                if not returned["service_available"] or returned["generation"] in {first["generation"], second["generation"]}:
                    raise AssertionError(f"Restarted service reused its history: {returned}")
            browser.record(
                hub, OUTPUT, story=STORY, snapshots=[first, second, stopped, absent, returned],
                agent_image=docker("image", "inspect", "-f", "{{.Id}}", agent.image),
                inputs="Native Linux agent, Linux VM memory, disposable loopback HTTP metrics and inventory",
                pending="Confirm against an authorized running vLLM model on a physical Spark",
            )


if __name__ == "__main__":
    main()
