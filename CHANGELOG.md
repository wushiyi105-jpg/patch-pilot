# Changelog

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
