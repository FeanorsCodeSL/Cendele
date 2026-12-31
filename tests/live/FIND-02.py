import tempfile
from contextlib import ExitStack
from pathlib import Path

from agents import snapshot
from chromium import dashboard
from engines import HUB, engine_host, forbidden, reporting_agent, spark_network
from hub import docker, installation, native_arch, wait_until
from membership import sign_in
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
            agent = stack.enter_context(reporting_agent(admin, engines, "Mixed Spark", Path(folder)))
            for port, (program, behavior, _) in STARTED.items():
                engines.start(program, port, **behavior)
            sign_in(browser, hub)
            browser.click('a[href^="/sparks/"]:not([href="/sparks/new"])')

            def cards() -> dict[str, dict]:
                rows = browser.script("""
                    return [...document.querySelectorAll("[data-discovery] li")].map(card => ({
                        source: card.querySelector("p").innerText, label: card.querySelector("strong").innerText,
                        state: card.dataset.service, hint: card.querySelector("[data-limited]")?.innerText ?? ""}))
                """)
                return {row["source"].rsplit(":", 1)[1]: row for row in rows}

            def shown(port: int) -> bool:
                _, behavior, name = STARTED[port]
                card = cards().get(str(port), {})
                return card.get("state") == "available" and card["label"] == behavior["models"][0] and name in card["source"]

            wait_until(lambda: all(map(shown, STARTED)), "Showing six engines with their models", timeout=30)
            mixed = cards()
            if "--enable-metrics" not in mixed["9002"]["hint"] or any(mixed[str(port)]["hint"] for port in STARTED if port != 9002):
                raise AssertionError(f"Unexpected hints: {mixed}")
            browser.script('document.querySelector("[data-discovery]").scrollIntoView()')
            browser.screenshot(OUTPUT / "mixed-engines.png")
            first = snapshot(admin)["agents"][0]["latest"]
            engines.stop(9003)
            wait_until(lambda: cards()["9003"]["label"] == "Service unavailable", "Showing the stopped engine", timeout=20)
            if not all(shown(port) for port in STARTED if port != 9003):
                raise AssertionError(f"Another engine changed: {cards()}")
            browser.screenshot(OUTPUT / "stopped-engine.png")
            if found := forbidden(engines.requests()):
                raise AssertionError(f"Forbidden requests: {found}")
            browser.record(
                hub, OUTPUT, story=STORY, snapshots=[first, snapshot(admin)["agents"][0]["latest"]],
                agent_image=docker("image", "inspect", "-f", "{{.Id}}", agent.image), cards=[mixed, cards()],
                inputs="Native Linux agent sharing a process namespace with six simulated engines that log every request",
                pending="Confirm against real engines on a physical Spark",
            )


if __name__ == "__main__":
    main()
