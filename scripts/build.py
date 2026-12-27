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
        header = match[1].replace("(_", "(").replace(", _", ", ").replace("mut _", "mut ")
        body = "\n    ".join(snippets)
        tail = text[match.end():]
        if hook in ("overview_panels", "detail_panels"):
            body = 'let panels = ""\n    ' + body + '\n    panels'
            tail = tail.replace(' "" }', '\n}', 1)
        elif hook == "initial_reading":
            tail = tail.replace(" _value.clone() }", " value.clone() }", 1)
        elif hook == "snapshot_view":
            tail = tail.replace(" _latest.clone() }", " latest.clone() }", 1)
        text = text[:match.start()] + header + "\n    " + body + "\n    " + tail
    return text


def stage(role: str, folder: Path, testing: bool) -> Path:
    base = ROLES[role]
    source = ROOT / "src" / base
    shutil.copy(ROOT / "workspace.blood", folder)
    target = folder / "src" / base
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".blood", ".build", "assets"))
    manifest_path = source / "feature.json"
    if manifest_path.exists():
        roles = json.loads(manifest_path.read_text())
        for other, data in roles.items():
            if other == role:
                continue
            for name in data.get("files", []):
                owned = target / name
                if target not in owned.resolve().parents:
                    raise ValueError(f"Invalid staged path {name}")
                if name in data.get("shared", []):
                    owned.write_text(owned.read_text().replace(f"namespace {ROLES[other]}",
                                                               f"namespace {base}", 1))
                else:
                    owned.unlink(missing_ok=True)
    assets = target / "assets"
    assets.mkdir()
    manifest = target / "package.blood"
    package = manifest.read_text()
    transport = Path("/transport/libcendele_http.a")
    if role == "agent" and transport.is_file():
        shutil.copyfile(transport, target / "native" / transport.name)
        package = package.replace('libs: ["curl"', 'lib_dirs: ["native"]\n            libs: ["cendele_http"')
    owners = [base]
    hooks = {}
    for directory, data in features(role):
        owners.append(directory.name)
        for name in data.get("files", []):
            path = directory / name
            destination = target / name
            if path.suffix == ".blood":
                destination = destination.with_name(f"{directory.name}_{destination.name}")
            if destination.exists() or directory not in path.resolve().parents or target not in destination.resolve().parents:
                raise ValueError(f"Invalid or duplicate feature file {name}")
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, destination)
        if "extern" in data:
            spec = directory / data["extern"]
            if spec.suffix != ".ffi" or spec.resolve().parent != directory:
                raise ValueError(f"Invalid native interface {spec}")
            service = {"hub": "Hub", "agent": "Agent"}[role]
            header = f"pub extern service {service} {{"
            entry = target / "main.blood"
            source_text = entry.read_text()
            if source_text.count(header) != 1:
                raise ValueError(f"Missing native service {service}")
            declarations = "\n".join(f"    {line}" for line in spec.read_text().splitlines())
            entry.write_text(source_text.replace(header, header + "\n" + declarations))
        package = add_link_fields(package, data.get("link", {}))
        for hook, code in data.get("hooks", {}).items():
            hooks.setdefault(hook, []).append(code)
    for area in owners:
        tests = ROOT / "tests" / "blood" / area / role
        for path in sorted(tests.glob("*_tests.blood")):
            shutil.copyfile(path, target / f"{area}_{path.name}")
    if hooks:
        registry = target / "registry.blood"
        registry.write_text(extend_registry(registry.read_text(), hooks))
    if "linux: Link {" in package:
        flags = ["-Wall", "-Wextra", "-Werror"]
        if role == "agent" and Path("/driver/driver_version.h").is_file():
            flags.append("-DCENDELE_GB10")
            shutil.copytree("/driver", target / "driver")
            package = add_link_fields(package, {"include_dirs": [
                "driver", "driver/src/common/sdk/nvidia/inc", "driver/src/common/inc",
                "driver/src/nvidia/arch/nvalloc/unix/include",
            ]})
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
        if role == "hub":
            shutil.copytree(assets, output / "assets", dirs_exist_ok=True)
        if role == "agent" and Path("/transport").exists():
            for name in ("curl-COPYING", "curl-version"):
                shutil.copyfile(Path("/transport") / name, output / name)
            shutil.copyfile("/driver/COPYING", output / "nvidia-COPYING")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--out", type=Path, default=Path("/out"))
    parser.add_argument("--testing", action="store_true")
    options = parser.parse_args()
    build(options.role, options.out.resolve(), options.testing)
