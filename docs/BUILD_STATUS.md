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

- Local Windows 3.12: `ruff check patch_pilot tests scripts` clean; `pytest -q` 46 passed, 2 dependency
  deprecation warnings.
- Code commit `4b8369dd4b8a465ee94a4b1f78835c079a93ff58` / CI
  `47391947640`: source-map 3.10, source-map 3.12, wheel outside source, and ui-evidence all succeeded.
- JUnit artifacts: `junit-3.10` `15870571640`, `junit-3.12` `15870051864`; Chromium screenshots
  `ui-evidence` `15871545837`. The local suite is 46 tests; both source-map jobs passed.
- Clean wheel install outside the source tree: `init`, `sample`, `/health`, `/app/cases/new`, and
  `/static/app.css` all returned successfully after pinning FastAPI/OpenTelemetry compatibility.
- The `v0.1.0` tag remains unchanged. No new tag or Release is created for this review candidate.

## Not yet verified

- Real model quality, latency, or provider compatibility. CI uses a local synthetic HTTP endpoint.
- Real user trial, willingness to pay, or retention.
- An OS-level sandbox. Tests run as the current local user in the copied folder.

## Next action

Codex re-review against PP1—PP7, then a real BYOK trial if desired. Do not move `v0.1.0`.
