# Changelog

## 0.1.1 — 2026-12-05

- PP1: confirmed file scope now constrains `list_files`, `read_file`, and `search_text`; evidence must
  cite a confirmed excerpt and version; empty/out-of-scope/stale evidence cannot succeed.
- PP2: terminal writes require the current owner, a live lease, and the correct cancel semantics; a stale
  worker cannot overwrite a newer worker. Repeating an identical terminal write is idempotent.
- PP3: expired `running` tasks become visible `interrupted` rows with their checkpoint and call count
  kept. A new preview records `continued_from`; the old row is not presented as a resume.
- PP4: patch check/apply, run, and reset share a cross-process case lock; patches use immutable hash-named
  files; apply is bound to the reviewed workspace revision and patch hash; attempt and case land in one
  database transaction.
- PP5: timeout handling decodes each stream independently, caps collected output, stops the process tree,
  and labels the copied-folder run as a normal local subprocess rather than an OS sandbox.
- PP6: production HTTP client refuses redirects; synthetic HTTP tests cover success, 401/403, timeout,
  bad JSON, empty content, and redirect key leakage. Real Chromium now completes
  red → preview → tool observation → draft → apply → green → export → reset.
- PP7: reset restores the recorded baseline status/log, untracked new files appear in diff/export, and
  initial failure versus latest verification are separate sections. Attempt history survives reset.
- Pinned FastAPI `<0.166` and OpenTelemetry API `<1.46` so a clean wheel install does not resolve the
  incompatible telemetry logger signature.
- Removed the invented `15071889700@163.com` author email; the delivery record keeps the real contact.

## 0.1.0 — 2026-12-04

- First release candidate: managed case import, failure/diff bench, fixed pytest verification, patch
  check/apply, attempt history, Markdown/JSON export.
- Added encrypted user-supplied OpenAI-compatible configuration.
- Added one repair task that covers judgement, explanation, patch generation, and a read-only tool loop.
- Added Alembic schema, remote CI matrix, wheel smoke test, and browser screenshot evidence.
- Fixed invalid evidence reporting `succeeded`; it now returns `partial`.
- Kept the sample board text inside its pane on narrow screens and defaulted the assistant file selection
  to Python code rather than prose.
- Preserved `SYSTEMROOT`/`WINDIR` in the sanitized pytest environment so plugin imports work on Windows;
  added a regression test that also checks an API key is not inherited.
