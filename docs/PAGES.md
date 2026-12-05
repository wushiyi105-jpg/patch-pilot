# Pages and states

## Site map

| Page | Path | Role | Main content | Primary action | States | Mobile | Next |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Landing | `/` | visitor | one red test, one green test, the two-pane idea | Import a case | first use, sample | single column, sample log scrolls | `/app/cases/new` |
| Case queue | `/app` | local user | case strips, latest verification, active AI task | Open bench | empty, list, partial AI | stacked strips | `/app/cases/{id}` |
| New case | `/app/cases/new` | local user | sample choice, local folder path, scope warning | Copy into workspace | validation error, imported | full-width form | `/app/cases/{id}` |
| Repair bench | `/app/cases/{id}` | local user | failure log left, diff/verification right, attempts below | Run tests / Generate patch | red, green, patch-check failed, applied | panes stack, actions stay at top | assistant, export |
| Assistant preview | `/app/cases/{id}/assistant` | local user | goal, file scope, destination, config snapshot | Confirm task | no key, preview, budget | one column | `/app/tasks/{id}` |
| Task detail | `/app/tasks/{id}` | local user | status, judgement, explanation, evidence, tool trace, diff | Apply reviewed patch | queued, running, succeeded, partial, failed, cancelled | trace becomes accordion | case bench |
| Profile | `/app/me` | local user | display name, role, recent cases | Save | empty, saved | stacked fields | `/app` |
| Settings | `/app/settings` | local user | export default, data path, test command | Save | saved, reset | stacked | `/app/settings/ai` |
| Model access | `/app/settings/ai` | local user | base URL, model, masked key, config version | Save / Test | unconfigured, saved, verified, auth error | stacked | case assistant |
| Help | `/help` | visitor/user | what runs, what leaves the machine, recovery | Open queue | static | readable at 360 | `/app` |

## Workbench anatomy

The repair bench is the product's home. It has four bands:

1. **Case strip.** Oversized case number, title, workspace state, current test state, and the primary
   action. The primary action follows the state: `Run tests in copied workspace` when no result exists,
   `Retry tests` after a red result, `Review patch` when a draft exists, `Export record` when verification
   is green.
2. **Two work surfaces.** Left: the fixed command, last run time, and a scrollable test log with red/green
   lines. Right: the current `git diff --no-color`, patch draft, or verification summary. The two panes
   share a baseline so the user can compare line numbers without changing pages.
3. **Attempt rail.** One row per apply attempt: timestamp, patch size, check/apply/verify result, and a
   link to the stored log. A failed apply keeps the previous workspace and shows the exact git error.
4. **Context drawer.** Collapsed details for source path, imported file count, workspace size, and the
   fixed test command. It is open on first use and closed on return.

## Default and returning states

- **First use.** `/app` redirects to `/app/cases/new` when there are no cases. The new-case page offers the
  sample first and explains that the source folder is copied, not modified.
- **Returning.** `/app` shows the most recently updated case at the top, with the number of red tests and
  the last verification state. The most recent unfinished AI task appears in a side strip.
- **Empty.** No cases: a single start panel, no fake metrics. No diff: "No patch yet — generate a draft,
  paste one, or edit a file in an imported workspace." No AI task: the preview form.
- **Loading.** Buttons disable and show `Checking patch…` / `Running tests…`. The task page polls its JSON
  endpoint every 2 seconds while status is `queued` or `running`.
- **Partial.** A model task can finish with a valid judgement but an invalid or missing patch. The page
  labels it `Partial result`, keeps the explanation and evidence, and asks for another pass or a manual
  patch. No apply button.
- **Input error.** The form keeps the entered path and shows one correction: folder missing, no Python
  files, no tests, over 200 files, over 2 MB, or symlink refused.
- **External failure.** Model auth, rate limit, timeout, bad JSON, and changed configuration each have a
  distinct message. The original log and any prior draft remain.
- **Success.** Applying a checked patch reruns pytest and writes an attempt. The bench shows green with
  the exact pytest summary and offers the export.

## Mobile plan

At 360 and 390 CSS pixels the case strip stays at the top, the two work surfaces stack (failure first,
diff second), and the action row wraps without hiding the primary action. Target sizes are at least
44×44 CSS pixels. The diff keeps horizontal scrolling rather than shrinking text below 13px. The attempt
rail becomes cards. The task trace uses disclosure panels so the result stays above the fold.

At 768 pixels the two panes stay side by side but the attempt rail becomes two columns. At 1280 pixels the
bench uses a 12-column grid: 7 columns for failure, 5 for diff, with a narrow case index on the left.

## Keyboard and accessibility

- Skip link to the workbench.
- Visible focus ring using the amber accent; no focus hidden behind sticky headers.
- Diff and log panes are labelled regions; state is written in text, not colour alone.
- The file picker is a text path plus checkbox confirmation, not a drag-only interaction.
- Buttons and links use product verbs: `Copy case`, `Run tests`, `Generate patch`, `Check and apply`,
  `Export record`, `Cancel task`.

## 0.2 review bay

- GET/POST `/app/cases/{id}/review`: file-level, numbered unified-diff review; POST preserves the original editing revision and does not mutate or execute. Stale revisions cannot be applied from the review page.
- GET `/app/cases/{id}/attempts/{attempt}`: case-owned historical patch and output alongside imported baseline.
- GET `/app/cases/{id}/attempts/{attempt}/patch.diff`: exact recorded patch download.
- The existing bench and assistant expose these pages; four-width browser evidence includes the review and historical record.
