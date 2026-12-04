# References and originality notes

Reviewed 2026-12-04. Only the files listed below were inspected; nothing was copied into this repository.

## pytest — terminal reporting

- Repository: <https://github.com/pytest-dev/pytest>
- Branch / HEAD at review: `main` / `f0b067d1921ab1fcb96aa484aa9ce0574e1fe8c0`
- Licence: MIT
- Files inspected:
  - `src/_pytest/terminal.py` (blob `74ccd1bdadce6c46412ad5c3e7c99f579f985dd9`)
  - `testing/test_terminal.py` (blob `ffae7b7b1f6595717f35db6926bebf36a7abc484`)
- What was learned: pytest separates the short test summary from the full traceback and keeps a
  per-category report list. The workbench therefore stores one compact summary line and one expandable
  full log instead of flattening both into a single message.
- What was not taken: no pytest source, fixtures, output templates, or test cases. Patch Pilot calls the
  installed pytest binary as an external command and parses only the returned text.

## SWE-bench — patch and evaluation pairing

- Repository: <https://github.com/princeton-nlp/SWE-bench>
- Branch / HEAD at review: `main` / `02e7a74ffd0b707aab73d203fe87bdc7c76afc8e`
- Licence: MIT
- Files inspected:
  - `swebench/harness/run_evaluation.py` (blob `bf9680f8d910f274ffbba35d57ec5d0e47a96243`)
  - `swebench/harness/utils.py` (blob `2ee7bcbff56bbdef5db891f564f4397ecd8f19e6`)
- What was learned: a candidate patch is evaluated together with the test output produced after applying
  it; a failed apply leaves a dirty tree, so a retry must start from a clean state; `git apply --check`
  is a useful preflight before a real apply.
- What was not taken: no harness, Docker orchestration, dataset, parser, or evaluation code. Patch Pilot
  is a single local case with one copied workspace and one fixed pytest command, not a benchmark runner.

## Originality boundary

- The data model (`cases`, `attempts`, `assistant_tasks`, `ai_config`) is specific to this product.
- The visual system is an original hangar/dispatch board, not a copied dashboard template.
- The two-pane failure/diff bench, the patch-check gate, and the evidence validator are implemented here.
- Shared mechanisms only: local account settings, OpenAI-compatible adapter shape, and the AI task state
  machine are common portfolio mechanisms, rewritten for this domain.
