# Build status

Version 0.1.1 · review candidate for Codex PP1—PP7 re-review. This is not a commercial acceptance record.

## What changed in 0.1.1

- Confirmed scope now constrains every tool and every evidence citation; selected files are checked by
  hash and whole-workspace revision before confirmation, before each model/tool step, and before patch
  check. Empty or out-of-scope evidence cannot produce `succeeded`.
- Task terminal writes require the current owner, a live lease, and the correct cancel state. Expired
  workers become `interrupted` rows; they are not resumed or overwritten.
- Patch check/apply, test run, and reset use a cross-process case lock. Patches are immutable hash-named
  files; apply binds the reviewed revision and patch hash; attempt and case rows commit together.
- Runner timeout handling accepts bytes/None on either stream, caps output, stops the process tree, and
  no longer calls the copied folder an OS sandbox.
- Production HTTP client refuses redirects. Synthetic HTTP tests cover success, 401/403, timeout, bad
  JSON, empty content, and redirect key leakage.
- Real Chromium evidence runs the full red → preview → tool → draft → apply → green → export → reset loop
  at 1280/768/360 widths.
- Reset restores the baseline status/log; diff/export include untracked new files; initial failure and
  latest verification are separate.

## Verification status

- Local targeted tests passed during implementation, including the new lease, scope, revision, runner,
  HTTP, reset, and export cases. The reported full local suite is not being re-run as review evidence.
- Remote CI for this 0.1.1 commit is the evidence of record; fill the exact run and JUnit counts in
  `DOUBAO_FIX_REPORT.md` after it completes.
- The `v0.1.0` tag remains unchanged. No new tag or Release is created for this review candidate.

## Not yet verified

- Real model quality, latency, or provider compatibility. CI uses a local synthetic HTTP endpoint.
- Real user trial, willingness to pay, or retention.
- An OS-level sandbox. Tests run as the current local user in the copied folder.

## Next action

Codex re-review against PP1—PP7, then a real BYOK trial if desired. Do not move `v0.1.0`.
