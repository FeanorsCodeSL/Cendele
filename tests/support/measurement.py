import os
from pathlib import Path
from tempfile import TemporaryDirectory

from hub import docker

COMMAND = ("measure", "compare", "--input", "/data/trials.json", "--output", "/data/report.json")
SECONDS = 900
SPARKS = ("north", "east", "west")
CONDITIONS = {
    "hardware": "three-sparks-v1", "model": "Acorn", "workload": "replay-v1",
    "prompt_mix": "mixed-v2", "warmup": "two-minutes",
    "elapsed_s": SECONDS, "samples": 900, "missed": 0,
}


def compare(source: str, *, command: tuple[str, ...] = COMMAND, reject: bool = False) -> str:
    user = ("--user", f"{os.getuid()}:{os.getgid()}") if hasattr(os, "getuid") else ()
    root = Path(".artifacts").resolve()
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as folder:
        trials = Path(folder, "trials.json")
        report = Path(folder, "report.json")
        trials.write_bytes(source.encode("utf-8"))
        docker("run", "--rm", "--network", "none", *user, "-v", f"{folder}:/data",
               os.environ["CENDELE_MEASURE"], *command, reject=reject)
        if trials.read_bytes() != source.encode("utf-8"):
            raise AssertionError("Comparison modified the trial data")
        if reject:
            if report.exists():
                raise AssertionError("A rejected comparison left a report")
            return ""
        return report.read_text("utf-8")


def empty_hub(placement: str) -> dict:
    return {
        **CONDITIONS, "placement": placement, "scenario": "empty_hub", "pair": "empty",
        "enabled": True, "order": 1, "requests": 0, "generation_tps": 0, "first_token_ms": None,
        "costs": [_cost("empty_hub", "unpaired", 28, 21), _cost("container", "service", 32, 24)],
    }


def trials(placement: str, scenario: str) -> list[dict]:
    readings = [
        ("a", (42.5, 161.5), (41.25, 172)),
        ("b", (39, 133.25), (40.5, 131.75)),
        ("c", (58, 138), (54.75, 141)),
    ]
    idle = scenario.startswith("idle")
    rows = []
    for pair, baseline, monitored in readings:
        sequence = (True, False) if pair == "b" else (False, True)
        for order, enabled in enumerate(sequence, 1):
            generation, latency = monitored if enabled else baseline
            rows.append({
                **CONDITIONS, "placement": placement, "scenario": scenario, "pair": pair,
                "enabled": enabled, "order": order, "requests": 0 if idle else 180,
                "generation_tps": 0 if idle else generation, "first_token_ms": None if idle else latency,
                "missed": 30 if enabled and scenario.startswith("outage") else 0,
                "costs": _resources(placement, scenario, enabled),
            })
    return rows


def _cost(kind: str, name: str, peak: int, steady: int, cpu_s: float = 2.25,
          rx_bps: int = 1536, tx_bps: int = 2048, written_bytes: int = 0) -> dict:
    return {
        "kind": kind, "name": name, "peak_mib": peak, "steady_mib": steady,
        "cpu_s": cpu_s, "rx_bytes": SECONDS * rx_bps, "tx_bytes": SECONDS * tx_bps,
        "written_bytes": written_bytes,
    }


def _resources(placement: str, scenario: str, enabled: bool) -> list[dict]:
    hosts = [*SPARKS, "nas"] if placement == "truenas" else SPARKS
    costs = [_cost("host", name, 81920, 80000, 2170 if enabled else 2160, 40000, 50000, 4096)
             for name in hosts]
    if enabled:
        costs.extend(_cost("agent", f"agent-{name}", 9, 7) for name in SPARKS)
        costs.extend([_cost("hub", "paired", 38, 31, 9, 6800, 5800, 4096),
                      _cost("container", "service", 42, 34, 11, 7100, 6000, 8192)])
        if scenario.endswith("-2"):
            costs.append(_cost("browser", "two-tabs", 620, 480, 36, 5500, 2300))
    return costs
