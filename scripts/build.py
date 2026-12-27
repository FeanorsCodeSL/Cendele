import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLES = {"hub": "access", "agent": "registration", "measure": "measurement"}


def features(role: str) -> Iterator[tuple[Path, dict]]:
    pending = {}
    for manifest in sorted((ROOT / "src").glob("*/feature.json")):
        data = json.loads(manifest.read_text())
        if role in data:
            pending[manifest.parent.name] = (manifest.parent, data[role])
    ready = {ROLES[role]}
    while pending:
        for name, (directory, data) in pending.items():
            if ready.issuperset(data.get("requires", [])):
                yield directory, data
                ready.add(name)
                del pending[name]
                break
        else:
            raise ValueError(f"Unresolved {role} dependencies: {list(pending)}")


def add_link_fields(text: str, items: dict[str, list[str]]) -> str:
    for field, values in items.items():
        if not values:
            continue
        if field not in {"symbols", "libs", "c_sources", "c_flags", "include_dirs"}:
            raise ValueError(f"Unknown link field {field}")
        values = ", ".join(json.dumps(value) for value in dict.fromkeys(values))
        match = re.search(rf"\b{field}:\s*\[", text)
        if match:
            start = match.end()
            separator = "" if text[start:].lstrip().startswith("]") else ", "
            text = text[:start] + values + separator + text[start:]
        else:
            link = "linux: Link {"
            if link not in text:
                raise ValueError("Missing native linker declaration")
            text = text.replace(link, f"{link}\n            {field}: [{values}]", 1)
    return text


def extend_registry(text: str, additions: dict[str, list[str]]) -> str:
    for hook, snippets in additions.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", hook):
            raise ValueError(f"Invalid extension point {hook}")
        pattern = rf"(pub fn {hook}\([^\n]*?\) [^{{\n]*needs \{{[^}}]*\}} \{{)"
        match = re.search(pattern, text)
        if not match:
            raise ValueError(f"Undefined extension point {hook}")
        header = match[1].replace("(_", "(").replace(", _", ", ")
        body = "\n    ".join(snippets)
        tail = text[match.end():]
        if hook == "overview_panels":
            body = 'let panels = ""\n    ' + body + '\n    panels'
            tail = tail.replace(' "" }', '\n}', 1)
        text = text[:match.start()] + header + "\n    " + body + "\n    " + tail
    return text


def stage(role: str, folder: Path, testing: bool) -> Path:
    base = ROLES[role]
    source = ROOT / "src" / base
    shutil.copy(ROOT / "workspace.blood", folder)
    target = folder / "src" / base
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".blood", ".build", "assets"))
    assets = target / "assets"
    assets.mkdir()
    manifest = target / "package.blood"
    package = manifest.read_text()
    hooks = {}
    for directory, data in features(role):
        for name in data.get("files", []):
            path = directory / name
            destination = target / name
            if destination.exists() or directory not in path.resolve().parents or target not in destination.resolve().parents:
                raise ValueError(f"Invalid or duplicate feature file {name}")
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, destination)
        package = add_link_fields(package, data.get("link", {}))
        for hook, code in data.get("hooks", {}).items():
            hooks.setdefault(hook, []).append(code)
    if hooks:
        registry = target / "registry.blood"
        registry.write_text(extend_registry(registry.read_text(), hooks))
    if "linux: Link {" in package:
        flags = ["-Wall", "-Wextra", "-Werror"]
        if testing:
            flags.append("-DCENDELE_TESTING")
        package = add_link_fields(package, {"c_flags": flags})
    manifest.write_text(package)
    if role == "hub":
        for path in sorted((ROOT / "src").glob("*/assets/*")):
            if not path.is_file() or (assets / path.name).exists():
                raise ValueError(f"Invalid or duplicate asset {path.name}")
            shutil.copy(path, assets)
    return assets


def build(role: str, output: Path, testing: bool) -> None:
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as working:
        folder = Path(working)
        assets = stage(role, folder, testing)
        for args in (
            ["check"],
            ["test", "--release", "--engine", "native"],
            ["build", f"{ROLES[role]}.main", "--release", "--opt", "s", "-o", str(output / "cendele")],
        ):
            subprocess.run(["blood", *args], cwd=folder, check=True,
                           env={**os.environ, "BLOOD_OFFLINE": "1", "BLOOD_NO_VERDICT_CACHE": "1"})
        shutil.copytree(assets, output / "assets", dirs_exist_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--out", type=Path, default=Path("/out"))
    parser.add_argument("--testing", action="store_true")
    options = parser.parse_args()
    build(options.role, options.out.resolve(), options.testing)
