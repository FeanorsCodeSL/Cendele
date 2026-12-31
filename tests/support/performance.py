from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Iterator


class Stream(BaseHTTPRequestHandler):
    samples = 0

    def log_message(self, format: str, *args: object) -> None:
        pass

    @classmethod
    def scrape(cls) -> str:
        cls.samples += 1
        reset = Path("/tmp/reset").exists()
        slow = Path("/tmp/slow").exists()
        tokens = 1000 + 42 * min(cls.samples, 12) + 10 * max(0, cls.samples - 12)
        arrivals = 20 if slow else 19 if cls.samples >= 30 else 0
        if reset:
            tokens, arrivals = 0, 0
        fast = min(18, arrivals)
        print(cls.samples, tokens, arrivals, fast)
        return (
            f'vllm:generation_tokens_total{{model_name="Acorn",engine="0"}} {tokens}\n'
            'vllm:num_requests_running{engine="0"} 1\n'
            'vllm:num_requests_waiting{engine="0"} 3\n'
            'vllm:kv_cache_usage_perc{engine="0"} 0.375\n'
            f'vllm:time_to_first_token_seconds_count{{engine="0"}} {arrivals}\n'
            f'vllm:time_to_first_token_seconds_bucket{{le="0.1",engine="0"}} {fast}\n'
            f'vllm:time_to_first_token_seconds_bucket{{le="0.2",engine="0"}} {arrivals}\n'
            f'vllm:time_to_first_token_seconds_bucket{{le="+Inf",engine="0"}} {arrivals}\n'
        )

    def do_GET(self) -> None:
        if self.path == "/metrics":
            body = self.scrape()
        elif self.path == "/v1/models":
            body = '{"data":[{"id":"Acorn","owned_by":"vllm"},{"id":"Acorn-chat","owned_by":"vllm"}]}'
        else:
            self.send_error(404)
            return
        payload = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def served(kind: str, port: int, *engines: dict, generation: str = "run-1") -> dict:
    return {"endpoint": f"127.0.0.1:{port}", "generation": generation, "names": ["Acorn-" + kind],
            "engines": list(engines), "available": True, "kind": kind}


def engine_cards(browser) -> dict:
    return browser.script("""
        const text = node => node?.getClientRects().length ? node.innerText.trim() : ""
        const panel = document.querySelector("[data-inference]")
        const services = [...panel.querySelectorAll("[data-inference-service]")].map(card => [
            card.dataset.inferenceService, {
                source: text(card.querySelector("[data-inference-source]")),
                summary: text(card.querySelector("[data-inference-summary]")),
                engines: Object.fromEntries([...card.querySelectorAll("[data-engine]")].map(engine => [
                    engine.dataset.engine, Object.fromEntries(
                        ["rate", "average", "running", "waiting", "cache", "p95", "first-count"].map(key =>
                            [key, text(engine.querySelector("[data-" + key + "]"))]))
                ]))
            }])
        return {totals: text(panel.querySelector("[data-inference-totals]")), services: Object.fromEntries(services)}
    """)


@contextmanager
def counter_stream(network: str) -> Iterator[str]:
    from chromium import IMAGE
    from hub import docker, wait_until

    container = docker("run", "-d", "--network", "container:" + network, "--entrypoint", "python3",
                       "-v", f"{Path(__file__).resolve()}:/stream.py:ro", IMAGE, "-u", "/stream.py")
    try:
        wait_until(lambda: "ready" in docker("logs", container), "Starting a controlled vLLM metrics endpoint")
        yield container
    finally:
        docker("rm", "-fv", container)


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 8000), Stream) as server:
        print("ready")
        server.serve_forever()
