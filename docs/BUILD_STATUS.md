# Build status

## Evidence release 0.2.1

Test-only release from accepted cf0b10f lineage. It adds direct regression coverage for the existing
`Model access is not configured` preview failure and `Model access was removed after preview` confirm
failure. Model judgment, explanation and the unified diff still enter the task result and the formal
repair record; there is no rules-only patch path. Runner, protocol, UI and apply gates are unchanged.

## Focus candidate 0.2.0

Codex-owned iteration from accepted cf0b10f, retaining all closed PP fixes. Review pages and attempt downloads are implemented on codex/product-focus-20261205; final CI identity is recorded in the portfolio focus review. No local project tests or real provider keys are used. The copied workspace is still not an OS sandbox.


Version 0.1.4 · review candidate for the two remaining Codex items (PP1a-R and PP5a-W2). This is
not a commercial acceptance record.

## What changed in 0.1.4

- **PP1a-R:** the exact model response is kept in `raw_model_responses` for local audit, but assistant
  history is rebuilt from a schema allowlist before the next request. Unknown fields, oversized tool
  names, and oversized arguments are dropped or capped; each replay message and the whole message
  history have explicit limits. The synthetic HTTP regression checks every message and the serialized
  body, not only the final observation.
- **PP5a-W2:** the Windows launcher reads one byte and continues only for `b"1"`. EOF, an empty read,
  or any other byte exits with code 2 before pytest starts. The Windows job exercises valid, wrong, and
  closed-stdin cases in addition to the existing job-object containment tests.

## What changed in 0.1.3

- **PP1a:** every tool result, including errors and unknown tool names, now passes through the same
  outbound gate before it can enter a model request: 6,000 characters per observation and 12,000
  characters per task. Unknown names are bounded before they are quoted. The task stops as `partial`
  when the data budget cannot fit another observation instead of appending an uncounted budget notice.
  Tool lines are committed to `sent_lines` only after the next model request has actually been sent;
  a fourth-step tool result that never reaches a fifth request cannot support `succeeded`.
- **PP5a-W:** the Windows branch now starts a small launcher first, assigns it to the job object, then
  releases it with a one-byte stdin handshake before the launcher starts pytest. The target and its
  descendants are therefore already inside the job when they first run. A containment failure kills the
  waiting launcher and never starts the target. A dedicated `windows-latest` CI job runs the runner
  lifecycle tests and uploads Windows JUnit.

## Retained from 0.1.2

- **PP4a:** the manual "Check and apply" form carries the workspace revision shown to the user. Missing
  or stale revisions are rejected before a patch file is written or `git apply` runs. Case locks use
  bounded non-blocking retries and return a clear conflict.
- **PP6a:** CI uploads `artifacts/ui/case-record.md`, `artifacts/ui/case-record.json`, and
  `artifacts/ui/loop-summary.json` next to the screenshots, using an explicit allowlist.
- **PP5a runner:** stdout/stderr are drained into bounded memory, capped at 200,000 bytes, and marked
  when truncated. POSIX descendants are stopped through the retained process group; Windows uses the
  kill-on-close job object. The intake confirmation states that copied code runs with local-user
  permissions and is not an OS sandbox.

## Verification status

- Remote CI is the only project test run for this candidate; no local pytest/E2E is claimed.
- The workflow covers Python 3.10/3.12 Linux source maps, a source-tree-external wheel smoke test, real
  Chromium evidence, and a dedicated Windows runner job. Exact run and artifact IDs are recorded in
  `reviews/patch-pilot-v0.1.0-20261205/DOUBAO_FINAL_REPORT.md` for this candidate.
- New regressions cover: long unknown tool names, exhausted data budget, lines committed only after a
  real next request, an unsent fourth-step tool result that cannot support success, Windows containment
  failure without starting the target, and production-HTTP bodies that stay inside the same gate.
- The `v0.1.0` tag remains unchanged. No new tag or Release is created for this review candidate.

## Not yet verified

- Real model quality, latency, or provider compatibility. CI uses a local synthetic HTTP endpoint.
- Real user trial, willingness to pay, or retention.
- An OS-level sandbox. Tests run as the current local user in the copied folder.

## Next action

Codex re-review of PP1a and PP5a-W against the new SHA, same-SHA Linux and Windows CI, and the synthetic
HTTP outbound record. Do not move `v0.1.0`.
