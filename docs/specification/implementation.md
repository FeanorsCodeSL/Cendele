# Implementation map

Source path → owning capability. `KB-MAP` fails when a path that a `source_areas` glob in `docs/knowledge-base.json` matches has no row here.

| Source path | Capability |
|---|---|
| `scripts/docs/**` | [Engineering](engineering/README.md) |
| `src/access/**` | [Access](access/README.md) |
| `deploy/hub/**` | [Access](access/README.md) |
| `workspace.blood`, `.dockerignore`, `scripts/*.py`, `.github/workflows/**`, `tests/support/**`, `tests/blood/**` | [Engineering](engineering/README.md) |
| `src/registration/**` | [Registration](registration/README.md) |
| `deploy/agent/**` | [Registration](registration/README.md) |
| `src/hardware/**`, `tests/native/hardware/**` | [Hardware](hardware/README.md) |
| `src/history/**` | [History](history/README.md) |
| `src/discovery/**`, `tests/native/discovery/**` | [Discovery](discovery/README.md) |
| `src/inference/**` | [Inference](inference/README.md) |
| `src/membership/**` | [Membership](membership/README.md) |
| `src/overview/**` | [Overview](overview/README.md) |
| `src/measurement/**` | [Measurement](measurement/README.md) |
| `tests/hardware/**` | [Measurement](measurement/README.md) |
