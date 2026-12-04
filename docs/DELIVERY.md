# Delivery record

This page indexes the 0.1.1 PP1—PP7 review candidate. It separates what the remote CI actually proves
from what still needs a human or a real model.

## Identity

- Product: Patch Pilot 0.1.1 (review candidate)
- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`
- Branch: `codex/initial-build`
- Previous tag: `v0.1.0` at `f3f0b22179491fe7f2c0fc91cc4d75c4bf6a06fe` (not moved)
- Licence: MIT
- Author: 罗之之 / 15071889700

## Review fixes

- PP1 confirmed scope constrains tools, outgoing excerpts, evidence, and version.
- PP2 terminal writes require owner, live lease, and cancel semantics; stale owners cannot overwrite.
- PP3 expired workers become visible `interrupted` rows with checkpoint/calls kept; new preview records
  `continued_from` instead of claiming resume.
- PP4 patch check/apply/run/reset share a cross-process lock; immutable patch files; revision and hash
  bound; attempt/case commit together.
- PP5 timeout bytes/None handling, output cap, process-tree stop, and honest local-subprocess boundary.
- PP6 production HTTP adapter refuses redirects; synthetic HTTP tests and a real Chromium full loop.
- PP7 baseline reset, untracked-file diff/export, and separate initial/latest logs.

## CI evidence

- Code commit: `4b8369dd4b8a465ee94a4b1f78835c079a93ff58`
- Workflow run: `47391947640` (source-map 3.10, source-map 3.12, wheel outside source, ui-evidence
  all succeeded)
- Artifacts: `junit-3.10` `15870571640`, `junit-3.12` `15870051864`, `ui-evidence` `15871545837`
- Local gate: `ruff` clean; `pytest -q` 46 passed on Windows 3.12.
- Clean wheel install outside the source tree: `init`, `sample`, `/health`, `/app/cases/new`, and
  `/static/app.css` returned successfully.

Exact evidence and limits are also recorded in
`reviews/patch-pilot-v0.1.0-20261205/DOUBAO_FIX_REPORT.md`. Do not treat this candidate as accepted
before Codex re-review.

## Limits

- No real model call, real user trial, payment, or retention was verified.
- The copied folder is not an OS sandbox; tests run as the current local user.
- This is a local workbench, not a hosted service and not an autonomous coding agent.
