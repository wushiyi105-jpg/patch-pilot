# Build status

Version 0.1.2 · review candidate for the four remaining Codex items (PP4a, PP5a, PP1a, PP6a). This is
not a commercial acceptance record.

## What changed in 0.1.2

- **PP4a:** the manual "Check and apply" form carries the workspace revision shown to the user. Missing
  or stale revisions are rejected before a patch file is written or `git apply` runs. The submitted text
  is hashed into a new immutable patch file, so editing a draft does not inherit a stale review hash.
  The generated-task form keeps its reviewed revision and patch hash. Case locks use bounded
  non-blocking retries and return a clear conflict if another run/reset/apply holds the lock.
- **PP1a:** every tool observation is capped before it enters the model conversation: 6,000 characters
  per observation and 12,000 characters per task. Truncation is visible. Evidence validation uses the
  lines actually sent by the initial excerpt or a tool observation, so a line that was clipped and never
  sent cannot be cited.
- **PP6a:** CI now uploads `artifacts/ui/case-record.md`, `artifacts/ui/case-record.json`, and
  `artifacts/ui/loop-summary.json` next to the screenshots. The allowlist excludes SQLite, `secret.key`,
  and the rest of `artifacts/ui/data`.
- **PP5a runner:** stdout/stderr are drained into bounded memory, capped at 200,000 bytes, and marked
  when truncated. After normal parent exit, timeout, or error, descendants are stopped. POSIX uses the
  retained process group; Windows uses a kill-on-close job object. The intake confirmation now states
  that copied code runs with local-user permissions and is not an OS sandbox.

## Verification status

- Remote CI is the only project test run for this candidate; no local pytest/E2E is claimed.
- The workflow covers Python 3.10/3.12 source maps, a source-tree-external wheel smoke test, and real
  Chromium evidence. CI run `47473499111` passed all four jobs for commit
  `dacf2fa00426281be009455abdb978d01fd2b75c`: 52 tests per Python version, 0 failures/errors/skipped.
- Downloaded artifacts `junit-3.10` (15911864600), `junit-3.12` (15912642954), and `ui-evidence`
  (15912333579) are archived under
  `reviews/patch-pilot-v0.1.0-20261205/final-dacf2fa/`. The UI artifact contains 15 PNG files plus
  `case-record.md`, `case-record.json`, and `loop-summary.json`.
- New regressions cover: stale/missing manual revision rejection, a second-tab change that leaves the
  patch hunk applicable, tool-observation caps and sent-line evidence tracking, descendant cleanup after
  normal parent exit and timeout, and the 200,000-byte output cap.
- The `v0.1.0` tag remains unchanged. No new tag or Release is created for this review candidate.

## Not yet verified

- Real model quality, latency, or provider compatibility. CI uses a local synthetic HTTP endpoint.
- Real user trial, willingness to pay, or retention.
- An OS-level sandbox. Tests run as the current local user in the copied folder.

## Next action

Codex re-review of PP4a, PP5a, PP1a, and PP6a against the new SHA and same-SHA CI. Do not move `v0.1.0`.
