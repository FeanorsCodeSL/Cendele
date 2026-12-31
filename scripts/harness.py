import argparse
import os
import re
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
INTERRUPTED = {-signal.SIGINT, -signal.SIGTERM, 128 + signal.SIGINT, 128 + signal.SIGTERM, 0xC000013A}


def invoke(*args: str | Path, env: dict[str, str] | None = None) -> None:
    subprocess.run(args, cwd=ROOT, env=env, check=True)


def select_stories(selector: str) -> list[str]:
    defined = set()
    for path in ROOT.glob("docs/specification/*/stories/*.md"):
        defined.update(re.findall(r"^#### ([A-Z]+-\d{2}) — ", path.read_text("utf-8"), re.MULTILINE))
    if not defined or (selector != "all" and selector not in defined):
        raise SystemExit(f"Select all or a known story: {', '.join(sorted(defined))}")
    chosen = sorted(defined) if selector == "all" else [selector]
    for story in chosen:
        for folder in ("cases", "live"):
            path = TESTS / folder / f"{story}.py"
            if not path.is_file() or f"STORY:{story}" not in path.read_text("utf-8"):
                raise SystemExit(f"Missing story check or citation in {path}")
    return chosen


def build_image(scope: str, arch: str, testing: bool) -> tuple[str, str]:
    channel = "check" if testing else "live"
    name = f"cendele/hub:{scope}-{channel}-{arch}"
    invoke("docker", "build", "--platform", f"linux/{arch}", "--build-arg",
           f"TESTING={int(testing)}", "-t", name, "-f", "deploy/hub/Dockerfile", ".")
    return f"CENDELE_HUB_{arch.upper()}", name


def build_command(scope: str, role: str, arch: str, testing: bool) -> str:
    name = f"cendele/{role}:{scope}-{'check' if testing else 'live'}-{arch}"
    invoke("docker", "build", "--platform", f"linux/{arch}", "--build-arg", f"ROLE={role}",
           "--build-arg", f"TESTING={int(testing)}", "--target", f"{role}-check",
           "-t", name, "-f", "deploy/hub/Dockerfile", ".")
    return name


def export_binary(role: str, arch: str, testing: bool, dest: Path) -> str:
    dest.mkdir(parents=True, exist_ok=True)
    invoke("docker", "buildx", "build", "--platform", f"linux/{arch}", "--target", "binary",
           "--build-arg", f"ROLE={role}", "--build-arg", f"TESTING={int(testing)}",
           "--output", f"type=local,dest={dest}", "-f", "deploy/hub/Dockerfile", ".")
    return str(dest)


def run(live: bool) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("story")
    selector = parser.parse_args().story
    stories = select_stories(selector)
    scope = re.sub("[^a-z0-9]+", "-", ROOT.name.lower()).strip("-")[:48] or "local"
    if live:
        scope += "-" + selector.lower()
    invoke(sys.executable, "scripts/docs/check_knowledge_base.py")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = os.pathsep.join(map(str, (ROOT, TESTS / "support")))
    invoke("docker", "compose", "-f", "deploy/hub/compose.yaml", "config", "-q",
           env={**env, "CENDELE_BIND": "127.0.0.1"})
    for bind in ("127.0.0.1", "::1", "0.0.0.0"):
        invoke("docker", "compose", "-f", "deploy/hub/compose.release.yaml", "config", "-q",
               env={**env, "CENDELE_BIND": bind})
    native = subprocess.check_output(["docker", "version", "--format", "{{.Server.Arch}}"],
                                     text=True).strip()
    if native not in ("amd64", "arm64"):
        raise SystemExit(f"Unsupported Docker platform {native}")
    platforms = ("amd64", "arm64") if "HUB-01" in stories and not live else [native]
    with ThreadPoolExecutor(max_workers=2) as workers:
        env.update(workers.map(lambda arch: build_image(scope, arch, not live), platforms))
    if any(not story.startswith(("HUB-", "COST-", "INST-")) for story in stories):
        env["CENDELE_AGENT"] = build_command(scope, "agent", native, not live)
    if "COST-01" in stories:
        env["CENDELE_MEASURE"] = build_command(scope, "measure", native, not live)
    with tempfile.TemporaryDirectory(prefix="cendele-exports-") as export_root:
        if "INST-01" in stories:
            root_path = Path(export_root)
            env["CENDELE_EXPORT_AGENT_ARM64"] = export_binary(
                "agent", "arm64", not live, root_path / "agent-arm64"
            )
            env["CENDELE_EXPORT_MEASURE_AMD64"] = export_binary(
                "measure", "amd64", not live, root_path / "measure-amd64"
            )
            env["CENDELE_EXPORT_MEASURE_ARM64"] = export_binary(
                "measure", "arm64", not live, root_path / "measure-arm64"
            )
        failures = []
        for story in stories:
            suite = "live" if live else "cases"
            print(f"Running {story} ({suite})", flush=True)
            evidence = ROOT / ".artifacts" / story
            before = {path: path.stat().st_mtime_ns for path in evidence.glob("*")} if live else {}
            try:
                invoke(sys.executable, TESTS / suite / f"{story}.py", env=env)
            except subprocess.CalledProcessError as error:
                if live or selector != "all" or error.returncode in INTERRUPTED:
                    raise
                print(f"Failed {story} (exit {error.returncode})", file=sys.stderr, flush=True)
                failures.append(story)
            if live:
                if not any(path.is_file() and path.stat().st_size and before.get(path) != path.stat().st_mtime_ns
                           for path in evidence.glob("*")):
                    raise SystemExit(f"Missing live evidence for {story}")
    if failures:
        raise SystemExit(f"Failed {len(failures)} of {len(stories)} story suites. {', '.join(failures)}")
    print(f"Passed {len(stories)} story suites. {', '.join(stories)}")
