# Delivery record

This page is the short index for the first Patch Pilot delivery. It separates what the remote CI actually
proved from what still needs a human or a real model.

## Identity

- Product: Patch Pilot 0.1.0
- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`
- Branch: `codex/initial-build`
- Last code commit: `f6e39688074d16670c10844d9d81107f31c6d45b`
- Remote CI: [run 47374538765](https://github.com/wushiyi105-jpg/patch-pilot/actions/runs/47374538765)
- Licence: MIT
- Author: 罗之之 / 15071889700

## What was delivered

- A local, single-user repair bench for one small Python repository with a failing test.
- Sample case and local text-folder import into a copied workspace.
- One fixed verification command, `python -m pytest -q`, with a timeout and a sanitized environment.
- Failure log and working-tree diff side by side; patch check, explicit apply, rerun, reset, and attempt
  history.
- Markdown and JSON repair records.
- Local identity, settings, encrypted BYOK configuration, and one `repair_case` task covering judgement,
  explanation, patch generation, and a read-only tool loop.
- Alembic schema, Python 3.10/3.12 CI, wheel installation outside the source tree, HTTP smoke checks, and
  browser screenshots.

## CI evidence

| Job | Result | Evidence |
| --- | --- | --- |
| `source-map (3.10)` | success | 28 tests, 0 failures, 0 errors |
| `source-map (3.12)` | success | 28 tests, 0 failures, 0 errors |
| `wheel outside source` | success | build, clean install, init, sample, server, four HTTP paths |
| `ui-evidence` | success | Chromium flow and eight screenshots |

Artifact IDs on run `47374538765`:

- `junit-3.10`: `15859278743`
- `junit-3.12`: `15860482356`
- `ui-evidence`: `15859403722`

The browser job uses a deterministic fake model. The only real network target in a user run is the model
endpoint the user configures; no key is shipped and CI sends no third-party request.

## Screenshots

All eight files come from the `ui-evidence` artifact of run `47374538765`:

1. `01-landing-1280.png` — landing page, 1280 wide.
2. `02-case-bench-1280.png` — failure log and diff bench, 1280 wide.
3. `03-case-bench-390.png` — the same bench at 390 wide.
4. `04-task-result-1280.png` — judgement, explanation, diff, and tool trace, 1280 wide.
5. `05-task-result-360.png` — the same task result at 360 wide.
6. `06-queue-1280.png` — case queue, 1280 wide.
7. `06-queue-768.png` — case queue, 768 wide.
8. `07-landing-360.png` — landing page, 360 wide.

## Reproduce

```bash
uv sync --locked --extra dev
uv run patch-pilot init --data-dir ./data
uv run patch-pilot sample --data-dir ./data
uv run patch-pilot serve --data-dir ./data --port 8765
```

Open `http://127.0.0.1:8765/`. The sample intentionally fails one test. The manual patch gate works
without a model key; the assistant needs a user-supplied OpenAI-compatible endpoint and key.

## Limits

- No real model call, real user trial, payment, or retention was verified.
- Windows file-permission behaviour beyond the local development machine is not covered.
- This is a local workbench, not a hosted service and not an autonomous coding agent.
