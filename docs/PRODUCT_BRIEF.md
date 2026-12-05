# Patch Pilot — product brief

Version 0.1.2 · 2026-12-05

## One-sentence boundary

For a developer with a small Python repository and one failing test, Patch Pilot turns the failure log
into a patch draft, an explicit evidence trail, and a copied-workspace verification record — without
giving a model a shell or applying an unreviewed change. The copied folder is not an OS sandbox; tests run
as the local user.

## Core user and moment

A solo developer has a small Python tool or exercise repository. A test fails before a release, and the
developer wants a second pair of eyes that can read the traceback, point at the relevant lines, propose a
minimal diff, and prove the diff passes the existing test. Today they paste the traceback and files into a
chat window, copy a patch back, run pytest manually, and lose the relationship between the failure and the
verification.

Patch Pilot keeps those three artefacts together: failure log, unified diff, verification log.

## First release

Input: a built-in sample case or a local folder of text files, explicitly imported into a managed copy.

Confirmation: the user reviews the parsed file list, the fixed test command, the failure log, and the
model destination before any model request. A model-generated patch is never applied automatically.

Result: a reviewable `patch.diff`, a status for the check/apply/verify steps, and an exportable repair
record. The case remains in the local workbench for a return visit.

Out of scope in 0.1.2: remote repositories, arbitrary commands, package installation, multi-user sharing,
automatic commits, automatic pull requests, and execution of untrusted target code outside the managed
workspace.

## Pages and navigation

- `/` public landing page with a real sample failure and a start action.
- `/app` case queue: open cases, latest verification state, and AI task state.
- `/app/cases/new` import a sample or local folder.
- `/app/cases/{id}` the two-pane repair bench: failure log on the left, diff/verification on the right.
- `/app/cases/{id}/assistant` scoped AI task preview and confirmation.
- `/app/tasks/{id}` running task with step trace, cancellation, and result.
- `/app/me` local identity and repair preferences.
- `/app/settings` export defaults and workspace facts.
- `/app/settings/ai` user-supplied OpenAI-compatible endpoint, model, and key.
- `/help` what runs where, what leaves the machine, and how to recover.

## Workbench decision

The default page after opening a case is the repair bench, because the user's next action is to compare
the failure with the code and decide whether to generate, edit, apply, or rerun. The main area is split:
the failure log and test command stay on the left; the current diff and verification outcome stay on the
right. A top strip carries the case identity, branch state, and primary action. The case queue is the
returning-user entry point when no case is open.

The visual language is a maintenance hangar rather than a generic dashboard: warm paper background, ink
text, safety amber for review, teal for verified, and oversized monospace case numbers. The two work
surfaces are deliberately adjacent so the user never loses the failure while reading a patch.

## Core result

A patch file plus a verification record that can be handed to another developer:

```text
patch.diff
verification.md
```

The Markdown record contains the case title, source kind, baseline failure, selected model destination,
judgement, explanation, evidence references, proposed diff, apply result, and final pytest output. JSON
contains the same fields for automation.

## Differentiation

The task structure borrows the idea of a patch/evaluation pair from SWE-bench: a candidate patch is only
meaningful together with the test log produced after applying it. The interface borrows the readable
short-summary discipline from pytest's terminal reporter. Patch Pilot makes the intermediate state more
concrete for a single small repository: the failure and diff are visible side by side, every model claim
must point at a real file line, and the apply gate is a local `git apply --check` followed by the existing
test command.

Representative checks:

- a sample threshold bug: one failing test, one passing test, patch changes `>` to `>=`;
- a local folder with no tests: refused with a correction message, source untouched;
- a model patch touching a path outside the workspace: rejected before apply;
- a model task cancelled after the first tool call: status is cancelled, no patch is applied;
- an imported folder larger than the text-file budget: refused, no partial workspace left behind.

## Business and maintenance assumptions

The first试用 unit is a solo developer or a small team maintaining a handful of Python utilities. The
value metric is a verified patch record, not a chat message. A plausible paid unit is a private local
workspace with unlimited cases; no price is claimed as validated. Running cost is the user's own model
API usage plus local disk. The product stores no analytics and makes no vendor request until the user
saves a key and confirms an assistant task.

## AI and rules split

The model receives only the selected failure log, selected file excerpts, and the user's repair goal.
It returns a typed JSON object with a judgement, explanation, evidence references, a unified diff, and an
optional next tool request. Python code validates evidence against the workspace, limits paths, checks the
diff with `git apply --check`, and owns all state changes. If the model is unavailable, the user can read
the log, edit a patch by hand, apply it, rerun pytest, and export the record without AI.
