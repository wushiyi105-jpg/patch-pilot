# Build status

Version 0.1.0 · release candidate with green remote CI. This is not a commercial acceptance record.

## Verified

- Repository: `https://github.com/wushiyi105-jpg/patch-pilot`, branch `codex/initial-build`, not a fork.
- Last code commit: `5b68ffa74da20c77fa74887ab6abb5a4d7ce7060`.
- Remote CI: [run 47376007325](https://github.com/wushiyi105-jpg/patch-pilot/actions/runs/47376007325), four jobs, all successful.
- Python 3.10 and 3.12: 29 tests each, 0 failures, 0 errors, 0 skipped.
- Local Windows 3.12: 29 tests passed. The runner keeps `SYSTEMROOT` and `WINDIR` in its sanitized
  environment; without them, pytest plugin imports fail on Windows before the case test can run. A
  regression test also asserts that an API key in the parent environment is not copied.
- Wheel job: build, install into a clean directory outside the source tree, initialize the database,
  create the sample case, start the server, and fetch `/health`, `/`, `/app/cases/new`, and
  `/static/app.css`.
- Browser job: real Chromium through Playwright; create the sample, save BYOK settings, preview,
  confirm, wait for the simulated model task, and capture eight screenshots at desktop and phone widths.
- Earlier failure [run 47372477093](https://github.com/wushiyi105-jpg/patch-pilot/actions/runs/47372477093)
  caught a real status bug: invalid evidence still reported `succeeded`. Commit `18fca44` now returns
  `partial`, and the regression is covered by `tests/test_ai.py::test_bad_evidence_becomes_partial`.

The `v0.1.0` tag is applied to the documentation commit containing this file. The last code change is the
commit above; the tag commit changes documentation only and has its own CI run. The repository Releases
page holds the exact tag SHA and release notes.

## Not yet verified

- Real model quality, latency, or provider compatibility. CI uses a deterministic fake model and makes no
  third-party request. A real key and endpoint have not been exercised.
- Real user trial, willingness to pay, or retention. No such claim is made.
- Windows-specific file permissions beyond the local development environment.

## Next action

Codex review and a real BYOK trial on a small repository. Any product change after this point should use a
new version number; do not move `v0.1.0`.
