from agents import native_agent, snapshot
from chromium import Browser, dashboard
from discovery import local_service, primary
from hub import docker, installation, native_arch, wait_until
from membership import (HEAD, HOST, NORTH, ONE_SIDED_PORT, OUTPUT, SHARED_PORT, SOUTH,
                        coordination, sign_in, start_agent, worker)
from web import Client

STORY = "STORY:GROUP-01"


def capture(browser: Browser, admin: Client, label: str, model: str, status: str, *workers: str) -> dict:
    observation = {}

    def ready() -> bool:
        current = snapshot(admin)
        roster = {node["name"]: node for node in current["agents"]}
        if set(roster) != {HEAD, *workers} or any(not node["latest"] for node in roster.values()):
            return False
        service = primary(roster[HEAD]["latest"])
        if service.get("names") != [model] or len(current["membership"]) != 1:
            return False
        match, = current["membership"]
        if match["status"] != status or match["generation"] != service["generation"]:
            return False
        if match["head"] != roster[HEAD]["id"] or match["endpoint"] != service["endpoint"]:
            raise AssertionError("Group does not identify the serving endpoint")
        if sorted(match["workers"]) != sorted(roster[name]["id"] for name in workers):
            raise AssertionError("Group does not match the connected workers")
        if match["eligible"] != (status != "unresolved"):
            raise AssertionError("Service eligibility disagrees with the review state")
        for name, port in ((NORTH, SHARED_PORT), (SOUTH, ONE_SIDED_PORT)):
            if name in workers:
                peers = roster[name]["latest"]["peers"]
                if not any(peer["worker"] and peer["remote_port"] == port for peer in peers):
                    return False
        if not browser.script("""
            const words = document.body.innerText
            return arguments[0].every(word => words.includes(word))
        """, [model, status.title(), HEAD, *workers]):
            return False
        observation.update(model=model, head=HEAD, workers=sorted(workers), status=match["status"],
                           eligible=match["eligible"], slot=current["now"])
        return True

    wait_until(ready, f"Waiting for {model} to appear as {status} with {len(workers)} workers", timeout=22)
    if status == "inferred":
        browser.script("""document.querySelector('a[href="/matches"]').scrollIntoView({block: "center"})""")
    if status == "unresolved":
        separate = browser.script("""
            const names = arguments[0]
            const cards = [...document.querySelectorAll("article")].filter(card => card.getClientRects().length)
            return names.every(name => cards.some(card => names.every(other =>
                card.innerText.includes(other) === (name === other))))
        """, [HEAD, *workers])
        if not separate or not browser.visible("Confirm match") or not browser.visible("Dismiss match"):
            raise AssertionError("Review did not show separate cards and both decisions")
    browser.screenshot(OUTPUT / f"{label}.png")
    return observation


def review(browser: Browser) -> bool:
    return browser.script("""
        const link = document.querySelector('[data-service-row] a[href="/matches"]')
        link?.click()
        return Boolean(link)
    """)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init(HOST)
        with (dashboard(hub) as browser, coordination(hub) as network,
              local_service(hub) as source, native_agent(hub.network) as head):
            admin = Client(hub)
            admin.sign_in()
            source.change("Atlas")
            start_agent(head, admin, HEAD)
            with worker(network, admin, NORTH, SHARED_PORT):
                sign_in(browser, hub)
                inferred = capture(browser, admin, "inferred", "Atlas", "inferred", NORTH)
                with worker(network, admin, SOUTH, ONE_SIDED_PORT):
                    wait_until(lambda: browser.visible("Unresolved"), "Waiting for a one-sided worker")
                    wait_until(lambda: review(browser), "Waiting for the review link beside the model")
                    candidate = capture(browser, admin, "candidate", "Atlas", "unresolved", NORTH, SOUTH)
                    browser.click('form[action$="/confirm"] button')
                    confirmed = capture(browser, admin, "confirmed", "Atlas", "confirmed", NORTH, SOUTH)
                    source.change("Birch")
                    switched = capture(browser, admin, "replacement", "Birch", "unresolved", NORTH, SOUTH)
                    if browser.visible("Atlas") or browser.visible("Decision saved"):
                        raise AssertionError("Review still displays the old model or decision")
                    browser.record(
                        hub, OUTPUT, story=STORY, snapshots=[inferred, candidate, confirmed, switched],
                        agent_image=docker("image", "inspect", "-f", "{{.Id}}", head.image),
                        inputs="Three native Linux agents in separate network namespaces, a loopback vLLM "
                               "fixture, two test processes with worker names and real TCP connections. "
                               "The second worker monitors a coordination port the head does not report.",
                        pending="Comparison with a physical three-Spark deployment running vLLM",
                    )


if __name__ == "__main__":
    main()
