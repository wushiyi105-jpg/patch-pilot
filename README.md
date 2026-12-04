# Patch Pilot

[![CI](https://github.com/wushiyi105-jpg/patch-pilot/actions/workflows/ci.yml/badge.svg?branch=codex/initial-build)](https://github.com/wushiyi105-jpg/patch-pilot/actions/workflows/ci.yml)

Patch Pilot is a local workbench for one narrow job: take a small Python repository with one red test,
turn the failure into a reviewable unified diff, apply that diff to a throwaway copy, and keep the
verification log beside the patch.

Version 0.1.0 is a release candidate with green remote CI on the last code commit; real model quality and
real-user retention are not verified. See [build status](docs/BUILD_STATUS.md) and
[delivery record](docs/DELIVERY.md).

It is not a general autonomous coding agent. It does not clone arbitrary repositories, execute an
arbitrary shell command, or send a patch anywhere. A case is a copied workspace under the product's own
private data directory. Verification runs one fixed command, `python -m pytest -q`, with a timeout.

## What the first version does

- Imports a built-in sample case or a local folder of text source files into a managed workspace.
- Captures the pytest failure log and current code diff in a two-pane workbench.
- Lets the user generate a patch draft with an OpenAI-compatible model configured with their own key.
- Shows the model's judgement, explanation, evidence, tool trace, and proposed diff before anything is applied.
- Applies a patch only after `git apply --check` succeeds, then reruns the fixed test command.
- Exports a Markdown or JSON repair record containing the failure, patch, and verification result.

## Quick start

```bash
uv sync --locked --extra dev
uv run patch-pilot init --data-dir ./data
uv run patch-pilot sample --data-dir ./data
uv run patch-pilot serve --data-dir ./data --port 8765
```

Open `http://127.0.0.1:8765/`. The sample case deliberately leaves one test red and one test green, so the
workbench has a real failure log on first use. The model key is optional until you open the assistant.

## Product boundary

- Local, single-user workbench. There is no account server, team sharing, or remote execution.
- The import form accepts a local folder only after the user confirms it; only text-like files are copied.
- Verification runs in the copied workspace, not in the source folder. The source folder is never modified.
- No network tools are registered for the model. The model can read and search files in the copied
  workspace and propose a diff, but it cannot run commands, install packages, or apply its own patch.
- A user-configured model endpoint is the only outbound business request. The key is encrypted at rest
  and never rendered back in full.

## Development

Python 3.10+ is supported. The CI matrix covers 3.10 and 3.12, an empty-database Alembic migration, a
wheel installed outside the source tree, HTTP health checks, and a simulated model task with no third-party
request.

```bash
uv sync --locked --extra dev
uv run pytest
```

Real model quality is not verified by CI. CI uses a deterministic fake model to test the protocol,
evidence validation, tool feedback branch, patch storage, and failure recovery.

## Documents

- [Product brief](docs/PRODUCT_BRIEF.md)
- [Pages and states](docs/PAGES.md)
- [AI capabilities](docs/AI_CAPABILITIES.md)
- [Dependencies](docs/DEPENDENCIES.md)
- [References and licence notes](docs/REFERENCES.md)
- [Build status](docs/BUILD_STATUS.md)
- [Delivery record](docs/DELIVERY.md)
