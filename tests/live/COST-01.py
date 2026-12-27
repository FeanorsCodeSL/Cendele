import json
import os
from pathlib import Path

from hub import docker
from measurement import COMMAND, compare, empty_hub, trials

STORY = "STORY:COST-01"
OUTPUT = Path(".artifacts/COST-01")
PLACEMENTS = ("truenas", "spark")
SCENARIOS = ("idle-0", "idle-2", "steady-0", "steady-2", "outage-0", "outage-2")


def rehearsal() -> list[dict]:
    records = []
    for placement in PLACEMENTS:
        records.append(empty_hub(placement))
        for scenario in SCENARIOS:
            rows = trials(placement, scenario)
            for row in rows:
                if row["enabled"] and row["requests"]:
                    if placement == "spark":
                        row["generation_tps"] -= 2
                    if scenario.startswith("outage"):
                        row["first_token_ms"] += 8
            records.extend(rows)
    return records


def check(records: list[dict], report: dict) -> None:
    if [row["trial"] for row in report["trials"]] != records:
        raise AssertionError("The report lost or changed trial observations")
    for row in report["trials"]:
        actual = {(r["kind"], r["name"]) for r in row["resources"]}
        expected = {(c["kind"], c["name"]) for c in row["trial"]["costs"]}
        if actual != expected:
            raise AssertionError(f"Missing resource scopes {expected - actual}")
    groups = {(g["placement"], g["scenario"]): g for g in report["groups"]}
    if set(groups) != {(p, s) for p in PLACEMENTS for s in SCENARIOS}:
        raise AssertionError(f"Unexpected comparison groups {list(groups)}")
    for (placement, scenario), group in groups.items():
        if group["status"] != "matched" or group["matched"] != 3:
            raise AssertionError(f"Unmatched rehearsal for {placement} {scenario}: {group}")
        if scenario.startswith("idle"):
            if group["first_token_delta_ms"] is not None:
                raise AssertionError("Idle periods have no first tokens")
            continue
        generation = group["generation_delta_tps"]
        latency = group["first_token_delta_ms"]
        if generation["mean"] != (-3 if placement == "spark" else -1):
            raise AssertionError(f"Unexpected generation change for {placement} {scenario}")
        if latency["mean"] != (12 if scenario.startswith("outage") else 4):
            raise AssertionError(f"Unexpected latency change for {placement} {scenario}")
        if generation["max"] - generation["min"] != 4.75 or latency["max"] - latency["min"] != 12:
            raise AssertionError(f"Unexpected variation for {placement} {scenario}")


def main() -> None:
    records = rehearsal()
    source = json.dumps(records, indent=2)
    raw = compare(source)
    report = json.loads(raw)
    check(records, report)
    image = docker("image", "inspect", "-f", "{{.Os}}/{{.Architecture}} {{.Id}}", os.environ["CENDELE_MEASURE"])
    evidence = {
        "story": STORY, "image": image, "command": ["cendele", *COMMAND],
        "trials": len(records), "groups": len(report["groups"]),
        "scope": "Local CLI rehearsal with networking disabled. No hardware performance claim.",
        "inputs": "All placement, workload, inference and resource measurements are synthetic.",
        "outage": "A simulated ten-second interruption across three agents gives 30 missed observations per run.",
        "pending": "Collect authorized paired trials on the three Sparks for both placements and verify recovery.",
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "trials.json").write_text(source, encoding="utf-8")
    (OUTPUT / "report.json").write_text(raw, encoding="utf-8")
    (OUTPUT / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(f"{STORY} rehearsed {len(records)} controlled trials on {image}. Hardware validation pending.")


if __name__ == "__main__":
    main()
