# AI capabilities

Patch Pilot uses one business task, `repair_case`, across four capabilities. The model receives only the
selected failure log, selected file excerpts, and the user's goal. It never receives the API key, and it
cannot call a shell. A confirmed scope is immutable and includes each selected file's hash plus the
whole-workspace revision.

## Target task

Given a case with a red pytest result, produce a minimal unified diff and enough evidence for a developer
to decide whether to apply it. After the user applies it, the product runs the existing test command and
stores the verification log beside the patch.

## Capability map

| Capability | What the model does | Input | Output | Code validation | UI entry |
| --- | --- | --- | --- | --- | --- |
| Judge | Classify the root cause, severity, confidence, and evidence lines | failure log, selected files, case title | `judgment` with `root_cause`, `severity`, `confidence`, `evidence[]` | each evidence path must be in the confirmed scope; each quote must occur in the excerpt actually sent and on the cited line; empty evidence cannot succeed; confidence clamped to 0–1 | task page `Judgement` panel |
| Explain | Explain the failure and the intended change in plain language | same context, plus tool observations | `explanation` string, max 4,000 chars | must be non-empty; displayed next to evidence, never used as a state change | task page `Why` panel |
| Generate | Write a unified diff | failure log, files, evidence, tool observations | `patch` unified diff, max 60 KB | path whitelist; no binary; `git apply --check`; apply bound to reviewed workspace revision and patch hash; no apply without a separate user action | task page diff + bench apply form |
| Plan | Choose a read-only tool, observe the result, then decide the next action or finish | tool schema, current observations, remaining step budget | `tool_request` or `null`; `next_action` note | only `read_file`, `search_text`, `list_files`; every tool limited to confirmed files; path/query/output limits; max 3 tool steps; every step is recorded | task page `Flight trace` |

Field entry is not a primary capability in this product. The import form is rule-based and the user can
correct every path or patch by hand.

## Request and response contract

`POST /app/cases/{id}/assistant/preview` stores a task in `awaiting_confirmation` with:

```json
{
  "case_id": "case_...",
  "goal": "Make the threshold test pass without changing the other behaviour.",
  "files": ["cart.py", "test_cart.py"],
  "destination": {"host": "api.example.com", "model": "example-model"},
  "config_version": 3,
  "config_fingerprint": "sha256:..."
}
```

No network request is made by preview. `POST /app/tasks/{id}/confirm` claims the task and starts a worker.
The first model call returns:

```json
{
  "judgment": {
    "root_cause": "The comparison excludes the threshold value.",
    "severity": "medium",
    "confidence": 0.91,
    "evidence": [{"path": "cart.py", "line": 2, "quote": "if subtotal_cents > 5000:"}]
  },
  "explanation": "The free-shipping branch starts above the threshold instead of at it.",
  "patch": "diff --git a/cart.py b/cart.py\n...",
  "tool_request": {"name": "read_file", "arguments": {"path": "test_cart.py"}},
  "next_action": "Read the boundary test before finalizing the diff."
}
```

When a tool is requested, the app executes it, appends the observation, and asks for a continuation. The
continuation may finish with the same fields or request another allowed tool. The final result is stored
as `result_json` with `judgment`, `explanation`, `patch`, `tool_trace`, `needs_review`, and `patch_check`.

## Tools

| Tool | Arguments | Returns | Limits |
| --- | --- | --- | --- |
| `list_files` | none | sorted relative paths from the confirmed scope only | confirmed files, up to 4 |
| `read_file` | `path`, optional `start`, `end` | numbered lines | path must be confirmed; 80 lines, 400 KB file cap |
| `search_text` | `query`, optional `path` | matching `path:line: text` | confirmed files only; 40 matches, query 1–120 chars, 6,000-char output cap |

Tools are dispatched from a fixed registry in `patch_pilot/app/assistant.py`. They open only confirmed
paths resolved under the case workspace. They never execute code, and they reject `..`, absolute paths,
symlinks outside the workspace, unselected files, and files over the text budget.

## Confirmation and state changes

- Preview shows exactly which files and destination will be sent and stores each file hash plus the
  whole-workspace revision. No network request is made.
- Confirm rechecks the selected hashes and workspace revision before the task becomes queued.
- Before every model call and every tool observation, the worker rechecks the selected hashes and the
  workspace revision. A changed file stops the task instead of sending stale content.
- Before every model call the worker re-reads the current config. If the key was deleted or replaced, or
  the fingerprint changed, the task stops with `configuration changed` and does not send another request.
- A generated patch is only a draft. `POST /app/cases/{id}/apply` verifies the reviewed revision and patch
  hash, writes an immutable hash-named patch file, runs `git apply --check`, applies it only on success,
  then runs `python -m pytest -q`. Check/apply/run/reset share a cross-process case lock.
- Cancel writes `cancel_requested=1`; the worker checks it before each call and after each model response.
- Budget is four model calls. The fourth call is final; no extra call is made after budget exhaustion.
- The task stores a checkpoint after each tool observation. If the worker lease expires, the row becomes
  `interrupted` with its checkpoint and call count kept. A new preview records `continued_from`; the old
  row is explicitly presented as stopped, not as a successful resume.

## Failure and fallback

| Failure | User sees | Recovery |
| --- | --- | --- |
| No config | `Model access is not configured` | Open `/app/settings/ai` |
| 401/403 | `The model rejected this key` | Replace key, test again |
| 429 | `Rate limited; no further calls were made` | Wait, then run a new task |
| Timeout | `The model did not answer within 45 seconds` | Retry or write a patch manually |
| Invalid JSON | `Model output did not match the repair schema` | Retry; the raw failure is not applied |
| Evidence mismatch | `One evidence quote was not found on the cited line` | Task becomes `partial`; evidence stays visible for review |
| Patch fails check | `git apply --check failed` + stderr | Edit the diff or regenerate |
| Key changed mid-task | `Configuration changed during the task` | Re-preview with the new config |

Without a model, the user can still read the failure, edit a patch in the bench, check and apply it, run
pytest, and export the record.

## Data sent to the model

The preview lists the selected files and the destination host/model. The request excludes the API key,
the SQLite database, the encryption key, and unselected files. The failure log is truncated to 8,000
characters and each file excerpt to 6,000 characters. The task page repeats the scope so the user can see
what was sent after the fact.

## CI simulation

CI starts a local synthetic HTTP server and configures it as the model endpoint. The app uses
`OpenAICompatibleClient`, not the in-process `FakeModelClient` branch. The server returns a first response
with a tool request, observes the real tool result, then returns a second response whose diff changes
`>` to `>=`. Separate endpoints cover 401/403, timeout, bad JSON, empty content, and a redirect that must
not receive the bearer key. The browser job then applies the patch through the real patch gate, runs real
pytest, downloads Markdown/JSON, and resets the workspace.

Real model quality remains unverified until the user configures their own endpoint and runs a task.
