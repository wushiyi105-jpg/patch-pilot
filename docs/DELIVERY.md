# Delivery record

This page indexes the 0.1.4 candidate for the two remaining Codex items (PP1a-R and PP5a-W2). It
separates what remote CI proves from what still needs a human or a real model.

## Identity

- Product: Patch Pilot 0.1.4 (review candidate)
- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`
- Branch: `codex/initial-build`
- Previous tag: `v0.1.0` at `f3f0b22179491fe7f2c0fc91cc4d75c4bf6a06fe` (not moved)
- Licence: MIT
- Author: 罗之之 / 15071889700

## Remaining review fixes

- **PP1a-R:** the raw model response is retained only in the local audit table. Replay history is rebuilt
  from known fields with explicit caps: 12,000 characters per assistant replay, 60,000 characters of
  whole message content, 8 evidence items, 2,000-character text fields, 8,000-character patch, and
  bounded tool arguments. Unknown and extra fields are not replayed.
- **PP5a-W2:** the Windows launcher reads one byte and starts pytest only for `b"1"`. EOF, an empty read,
  or a wrong byte exits non-zero before the target starts. The Windows CI job exercises valid, wrong, and
  closed-stdin cases, and still covers parent exit, timeout, output cap, and containment-failure cleanup.

## CI evidence

- Code commit and same-SHA workflow run: recorded in
  `reviews/patch-pilot-v0.1.0-20261205/DOUBAO_FINAL_REPORT.md` after the remote run.
- Jobs expected: Linux `source-map` 3.10/3.12, `wheel outside source`, `ui-evidence`, and
  `windows-runner`.
- Artifacts expected: Linux `junit-3.10`, `junit-3.12`, `ui-evidence`; Windows `junit-windows`.
- Remote-only project verification; no local pytest/E2E is claimed for this candidate.

Exact evidence and limits are also recorded in
`reviews/patch-pilot-v0.1.0-20261205/DOUBAO_FINAL_REPORT.md`. Do not treat this candidate as accepted
before Codex re-review.

## Limits

- No real model call, real user trial, payment, or retention were verified.
- The copied folder is not an OS sandbox; tests run as the current local user.
- This is a local workbench, not a hosted service and not an autonomous coding agent.
