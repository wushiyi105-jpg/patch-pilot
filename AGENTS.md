# Agent notes

- Product boundary: local single-user workbench; one copied Python case; one fixed test command.
- Never execute a model-proposed command. Only `read_file`, `search_text`, and `list_files` are registered.
- Never apply a patch without `git apply --check` and an explicit user action.
- Do not add real API keys, imported third-party repositories, or vendored templates.
- Tests may use an in-process model double for unit tests; the browser job uses a local synthetic HTTP
  endpoint through the production adapter. No third-party request in CI.
- Keep the failure log and diff adjacent in the UI; the product is not a generic chat surface.
