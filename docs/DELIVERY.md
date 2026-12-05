# Delivery record

This page indexes the 0.1.3 candidate for the two remaining Codex items (PP1a and PP5a-W). It separates
what remote CI proves from what still needs a human or a real model.

## Identity

- Product: Patch Pilot 0.1.3 (review candidate)
- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`
- Branch: `codex/initial-build`
- Previous tag: `v0.1.0` at `f3f0b22179491fe7f2c0fc91cc4d75c4bf6a06fe` (not moved)
- Licence: MIT
- Author: 罗之之 / 15071889700

## Remaining review fixes

- **PP1a:** tool outputs, errors, and unknown tool names all pass one outbound gate before entering a
  model request. The per-observation cap is 6,000 characters and the task data budget is 12,000
  characters. If the budget cannot fit another observation, the task stops as `partial`; it does not
  append an uncounted budget notice. `sent_lines` is committed only after the next model request is
  actually sent, so an unread fourth-step tool result cannot support `succeeded`.
- **PP5a-W:** Windows uses a waiting launcher. The runner assigns the launcher to the kill-on-close job
  object, then releases it with a one-byte stdin handshake; only then does it start pytest. Containment
  failure kills the launcher before the target starts. The Windows CI job exercises normal parent exit,
  timeout, output cap, and containment-failure cleanup, and uploads JUnit.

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
