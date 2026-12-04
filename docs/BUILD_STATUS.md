# Build status

Version 0.1.0 · local candidate, not yet accepted by Codex.

## Implemented

- Managed case workspace with sample and local text-folder import.
- Fixed pytest verification in a copied workspace with timeout and sanitized environment.
- Two-pane workbench, patch check/apply gate, attempt history, Markdown/JSON export.
- Local identity and settings; encrypted BYOK configuration.
- Four AI capabilities through one `repair_case` task: judge, explain, generate, plan with read-only tools.
- Alembic migration from an empty database.
- CI workflow for Python 3.10/3.12, migration, wheel installation outside the source tree, HTTP health
  checks, simulated model task, and browser screenshots.

## Not yet verified

- Real model quality, latency, or provider compatibility. The user must supply a key.
- Real user trial and retention. No such claim is made.
- Windows-specific file permissions beyond the local test environment.

## Next action

Run the remote CI on the first pushed commit, verify the migration and wheel steps, then record the exact
SHA and run URL in `TASKS.md` and `CURRENT_WORK.md`.
