import tempfile
from contextlib import ExitStack
from pathlib import Path

from agents import snapshot
from chromium import dashboard
from engines import HUB, engine_host, forbidden, reporting_agent, spark_network
from hub import docker, installation, native_arch, wait_until
from membership import ORIGIN, sign_in
from overview import models
from web import Client

STORY = "STORY:FIND-02"
OUTPUT = Path(".artifacts/FIND-02")
STARTED = {
    9001: ("vllm", {"models": ["Atlas"]}, "vLLM"),
    9002: ("sglang", {"models": ["Birch"], "metrics": ""}, "SGLang"),
    9003: ("tensorfold", {"models": ["Cedar"]}, "TensorFold"),
    9004: ("llama-server", {"models": ["Dahlia"]}, "llama.cpp"),
    9005: ("trtllm-serve", {"models": ["Elder"]}, "TensorRT-LLM"),
    11434: ("ollama", {"models": ["fern:1"], "runners": [9106]}, "Ollama"),
}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub, tempfile.TemporaryDirectory() as folder:
        hub.init(HUB)
        with ExitStack() as stack:
            browser = stack.enter_context(dashboard(hub))
            admin = Client(hub)
            admin.sign_in()
            engines = stack.enter_context(engine_host(stack.enter_context(spark_network(hub))))
            for port, (program, behavior, _) in STARTED.items():
                engines.start(program, port, **behavior)
            agent = stack.enter_context(reporting_agent(admin, engines, "Mixed Spark", Path(folder)))
            sign_in(browser, hub)
            browser.command("/url", {"url": ORIGIN + "/sparks/" + snapshot(admin)["agents"][0]["id"]})

            def cards() -> dict[str, dict]:
                rows = browser.script("""
                    return [...document.querySelectorAll("[data-discovery] li")].map(card => ({
                        source: card.querySelector("p").innerText, label: card.querySelector("strong").innerText,
                        state: card.dataset.service, hint: card.querySelector("[data-limited]")?.innerText ?? ""}))
                """)
                return {row["source"].rsplit(":", 1)[1]: row for row in rows}

            def shown(except_port: int | None = None) -> bool:
                visible = cards()
                for port, (_, behavior, name) in STARTED.items():
                    if port == except_port:
                        continue
                    card = visible.get(str(port))
                    if not card or card["state"] != "available" or card["label"] != behavior["models"][0] or name not in card["source"]:
                        return False
                return True

            def running() -> bool:
                return shown() and browser.script("""
                    const services = window.cendele.snapshot.agents[0].latest.services
                    return services.some(row => row.kind === "ollama" && row.engines.some(engine => engine.running > 0))
                """)

            wait_until(running, "Showing six engines including the Ollama runner", timeout=30)
            mixed = cards()
            if "--enable-metrics" not in mixed["9002"]["hint"] or any(mixed[str(port)]["hint"] for port in STARTED if port != 9002):
                raise AssertionError(f"Unexpected hints: {mixed}")
            browser.script('document.querySelector("[data-discovery]").scrollIntoView()')
            browser.screenshot(OUTPUT / "mixed-engines.png")
            first = snapshot(admin)["agents"][0]["latest"]
            engines.stop(9003)
            wait_until(lambda: cards().get("9003", {}).get("label") == "Service unavailable", "Showing the stopped engine", timeout=20)
            if not shown(9003):
                raise AssertionError(f"Another engine changed: {cards()}")
            browser.screenshot(OUTPUT / "stopped-engine.png")
            warning = cards()
            endpoint = "127.0.0.1:9003"

            def removed() -> bool:
                return browser.script("""
                    const sample = window.cendele.snapshot?.agents[0]?.latest
                    const panels = [...document.querySelectorAll("[data-inference-service]")]
                    return sample?.stopped?.includes(arguments[0]) && panels.length === 5 &&
                        panels.every(node => node.dataset.inferenceService !== arguments[0])
                """, endpoint) and "9003" not in cards() and shown(9003)

            wait_until(removed, "Removing Cedar from both panels and keeping the other five engines", timeout=60)
            remaining = cards()
            browser.screenshot(OUTPUT / "removed-engine.png")
            current = snapshot(admin)
            node = current["agents"][0]
            earlier = next(point for point in reversed(node["points"]) if point.get("observation")
                           and any(service["names"] == ["Cedar"] for service in point["observation"]["services"]))
            key = f'{current["boot"]}.{earlier["slot"]}'
            browser.command("/url", {"url": f"{ORIGIN}/?at={key}"})
            wait_until(lambda: browser.script("return window.cendele?.history?.selected") == earlier["slot"] and
                       any(row["name"] == "Cedar" for row in models(browser)["rows"]), "Restoring the pre-stop model")
            browser.screenshot(OUTPUT / "earlier.png")
            browser.click("#back-live")

            def overview(expected: set[str]) -> bool:
                view = models(browser)
                return (view["lines"] == len(view["rows"]) == len(expected) and
                        {row["name"] for row in view["rows"]} == expected)

            names = {config["models"][0] for port, (_, config, _) in STARTED.items() if port != 9003}
            wait_until(lambda: overview(names), "Removing Cedar's row and chart line on return to live")
            browser.screenshot(OUTPUT / "live-after-stop.png")
            engines.start("tensorfold", 9003, models=["Hazel"])
            wait_until(lambda: overview(names | {"Hazel"}), "Showing only the replacement model after restart", timeout=30)
            returned = snapshot(admin)["agents"][0]["latest"]
            original = next(row for row in first["services"] if row["endpoint"] == endpoint)
            replacement = next(row for row in returned["services"] if row["endpoint"] == endpoint)
            if original["generation"] == replacement["generation"] or replacement["names"] != ["Hazel"]:
                raise AssertionError(f"Unexpected replacement: {replacement}")
            browser.screenshot(OUTPUT / "returned-engine.png")
            if found := forbidden(engines.requests()):
                raise AssertionError(f"Forbidden requests: {found}")
            browser.record(
                hub, OUTPUT, story=STORY, snapshots=[first, node["latest"], returned], selected=key,
                agent_image=docker("image", "inspect", "-f", "{{.Id}}", agent.image), cards=[mixed, warning, remaining],
                inputs="Native Linux agent sharing a process namespace with six simulated engines that log every request",
                pending="Confirm against real engines on a physical Spark",
            )


if __name__ == "__main__":
    main()
