# Changelog

## 0.2.1 — 2026-12-09

- Test-only evidence release: add a direct regression for the missing-model and removed-after-preview
  failures; no runner, model protocol, UI, or apply gate changed.
- The new test proves preview never invents a task without a configured model and confirm refuses a
  configuration deleted after preview.

## 0.2.0 — focused review workflow

- Add file navigation, old/new line numbers and hunk diagnostics for read-only patch review.
- Keep original workspace revision and reviewed patch hash through explicit apply confirmation.
- Add case-scoped attempt pages, preserved baseline/output comparison and exact patch downloads.
- Extend remote behavioral and four-width Chromium evidence without changing the runner or model execution gates.


## 0.1.4 — 2026-12-05

- PP1a-R: the exact model response is retained in a local audit table, but it is no longer replayed
  verbatim. Assistant history is rebuilt from known schema fields with field, count, per-message, and
  whole-history caps. Unknown fields and oversized tool names/arguments cannot bypass the outbound gate.
- PP5a-W2: the Windows launcher starts pytest only after reading exactly `b"1"`; EOF, an empty read, or
  any other byte exits non-zero without starting the target. Windows CI covers valid, wrong, and closed
  stdin cases alongside the existing containment regressions.

## 0.1.3 — 2026-12-05

- PP1a: one outbound gate now covers successful output, errors, unknown tool names, and the exhausted
  data budget. Unknown names are bounded before display; the task stops as `partial` when another
  observation cannot fit. Tool lines enter `sent_lines` only after the next model request is sent, so a
  fourth-step result that never reaches a fifth request cannot support success.
- PP5a-W: Windows now waits in a launcher until the process is assigned to the kill-on-close job object,
  then starts pytest inside that job. Containment failure kills the launcher before the target starts.
  Added a `windows-latest` CI job with runner lifecycle JUnit.

## 0.1.2 — 2026-12-05

- PP4a: every product apply/check path now requires the current whole-workspace revision. The manual
  apply form carries the revision shown to the user, edited text is hashed from its actual submitted
  bytes, and a stale or missing revision is rejected before any file changes. Case locks use bounded
  non-blocking retries and return a clear conflict instead of failing in unlock/500 handling.
- PP5a: the runner keeps stdout/stderr in bounded memory, marks truncation at 200,000 bytes, and stops
  descendants after normal exit, timeout, or error. POSIX uses the retained process group; Windows uses
  a kill-on-close job object. Intake now explains local-user permissions and the absence of an OS
  sandbox before the copy/run confirmation.
- PP1a: every tool observation is capped before it enters the model conversation, with a 6,000-character
  per-observation and 12,000-character task-wide budget. Evidence can cite lines actually sent by an
  initial excerpt or a tool observation; truncated lines that were never sent cannot pass.
- PP6a: CI uploads the actual `case-record.md`, `case-record.json`, and `loop-summary.json` alongside
  screenshots, using an explicit allowlist rather than the whole evidence data directory.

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
