# Patch Pilot

[![CI](https://github.com/wushiyi105-jpg/patch-pilot/actions/workflows/ci.yml/badge.svg?branch=codex/initial-build)](https://github.com/wushiyi105-jpg/patch-pilot/actions/workflows/ci.yml)

Patch Pilot is a local workbench for one narrow job: take a small Python repository with one red test,
turn the failure into a reviewable unified diff, apply that diff to a throwaway copy, and keep the
verification log beside the patch.

Version 0.2.1 is a test-only evidence release on top of the 0.2.0 review candidate. Real model quality and
real-user retention are not verified. See [build status](docs/BUILD_STATUS.md) and
[delivery record](docs/DELIVERY.md).

It is not a general autonomous coding agent. It does not clone arbitrary repositories, execute an
arbitrary shell command, or send a patch anywhere. A case is a copied workspace under the product's own
private data directory. Verification runs one fixed command, `python -m pytest -q`, with a timeout.
The copied folder prevents edits to the source folder, but it is **not an OS sandbox**: tests run as the
current local user and can read outside the copied folder or use the network. Run only code you trust.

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
- Verification runs in the copied workspace, not in the source folder. The source folder is never modified
  by the copy/apply/reset path. The test process is still a normal local subprocess, not an OS sandbox.
- No network tools are registered for the model. The model can read and search only the confirmed files
  and propose a diff, but it cannot run commands, install packages, or apply its own patch.
- A user-configured model endpoint is the only outbound business request. Redirects are refused so a
  bearer key is not replayed to an unconfirmed host; the key is encrypted at rest and never rendered back
  in full.

## Development

Python 3.10+ is supported. The CI matrix covers 3.10 and 3.12, an empty-database Alembic migration, a
wheel installed outside the source tree, HTTP health checks, a synthetic model reached through the
production HTTP adapter, and a real Chromium red-to-green flow. A regression also asserts preview
fails with `Model access is not configured` and confirm fails after the key is removed; no rules-only
path is presented as a model patch.

```bash
uv sync --locked --extra dev
uv run pytest
```

Real model quality is not verified by CI. CI uses a local synthetic HTTP endpoint, not a third-party
model and not an in-process fake branch, to test protocol validation, scoped tools, evidence, patch
storage, the patch gate, and reset/export consistency.

## Documents

- [Product brief](docs/PRODUCT_BRIEF.md)
- [Pages and states](docs/PAGES.md)
- [AI capabilities](docs/AI_CAPABILITIES.md)
- [Dependencies](docs/DEPENDENCIES.md)
- [References and licence notes](docs/REFERENCES.md)
- [Build status](docs/BUILD_STATUS.md)
- [Delivery record](docs/DELIVERY.md)

## File-by-file review and attempt records

Use **Review by file first** on an edited patch, or **Review changes by file** on an assistant draft. The review shows old/new line numbers, additions, removals, source metadata and a SHA-256 identity. It makes no workspace change. Confirming the reviewed patch still uses the existing revision/hash check, apply check and fixed test command.

Open an attempt from the bench to compare its recorded output with the imported baseline and download the exact recorded patch. Attempt records remain available after reset. This view does not claim a new run or test-set equivalence.
