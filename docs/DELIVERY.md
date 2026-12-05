# Delivery record

This page indexes the 0.1.2 candidate for the four remaining Codex items (PP4a, PP5a, PP1a, PP6a). It
separates what remote CI proves from what still needs a human or a real model.

## Identity

- Product: Patch Pilot 0.1.2 (review candidate)
- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`
- Branch: `codex/initial-build`
- Previous tag: `v0.1.0` at `f3f0b22179491fe7f2c0fc91cc4d75c4bf6a06fe` (not moved)
- Licence: MIT
- Author: 罗之之 / 15071889700

## Remaining review fixes

- **PP4a:** all product apply/check entries require the current workspace revision. The manual form
  carries the revision visible when the page was rendered; a missing or stale revision is rejected
  before patch files or `git apply`. Edited text gets a fresh immutable hash. Lock contention returns a
  clear conflict.
- **PP5a:** runner output is capped at 200,000 bytes with a visible marker; descendants are stopped after
  normal exit, timeout, or error. POSIX uses a retained process group; Windows uses a kill-on-close job
  object. Intake explains local-user permissions and no OS sandbox before execution.
- **PP1a:** tool observations are capped at 6,000 characters each and 12,000 characters per task before
  entering the model conversation. Evidence may cite only lines actually sent; clipped lines cannot pass.
- **PP6a:** CI artifact allowlist includes the actual `case-record.md`, `case-record.json`, and
  `loop-summary.json`; no database, key, or evidence-data directory is uploaded.

## CI evidence

- Code commit and same-SHA workflow run: recorded after the remote run.
- Artifacts: `junit-3.10`, `junit-3.12`, and `ui-evidence` (15 PNG + three export/summary files),
  recorded after the remote run.
- Remote-only project verification; no local pytest/E2E is claimed for this candidate.

Exact evidence and limits are also recorded in
`reviews/patch-pilot-v0.1.0-20261205/DOUBAO_REMAINING_REPORT.md`. Do not treat this candidate as accepted
before Codex re-review.

## Limits

- No real model call, real user trial, payment, or retention was verified.
- The copied folder is not an OS sandbox; tests run as the current local user.
- This is a local workbench, not a hosted service and not an autonomous coding agent.
