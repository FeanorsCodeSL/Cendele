import json
import os
import re
import subprocess
import sys

HUB = "ghcr.io/feanorscodesl/cendele-hub"
PLATFORMS = ("linux/amd64", "linux/arm64")


def hub_smoke_commands(index: dict) -> list[list[str]]:
    images = {}
    for manifest in index.get("manifests") or []:
        annotations = manifest.get("annotations") or {}
        if annotations.get("vnd.docker.reference.type") == "attestation-manifest":
            continue
        platform = manifest.get("platform") or {}
        name = f"{platform.get('os')}/{platform.get('architecture')}"
        if name in PLATFORMS:
            images[name] = manifest.get("digest")

    commands = []
    for name in PLATFORMS:
        digest = images.get(name)
        if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"Published Hub index lacks a valid {name} manifest")
        commands.append(["docker", "run", "--rm", "--pull", "always", "--platform", name, f"{HUB}@{digest}", "hub"])
    return commands


def main() -> None:
    digest = os.environ.get("HUB_DIGEST", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        sys.exit("Missing or invalid HUB_DIGEST")
    raw = subprocess.check_output(
        ["docker", "buildx", "imagetools", "inspect", "--raw", f"{HUB}@{digest}"], text=True
    )
    try:
        commands = hub_smoke_commands(json.loads(raw))
    except ValueError as error:
        sys.exit(f"Hub index {digest}: {error}")
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True)
        output = (result.stdout + "\n" + result.stderr).strip()
        if result.returncode != 2 or "Usage: cendele hub" not in output:
            sys.exit(f"Hub smoke test failed for {command}, rc={result.returncode}:\n{output}")
        print(f"Verified {' '.join(command)}")


if __name__ == "__main__":
    main()
