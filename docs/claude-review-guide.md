# Claude review: a first-time guide

This guide explains what `.github/workflows/claude-review.yml` does, step by step, and how to use it day to day. It is written for someone who has not worked with an automated AI review before.

## Goal

The workflow reviews the code of every pull request automatically, each time it changes. It works in two phases:

1. **Preparation (free):** a shell script decides what needs a review. It uses no AI.
2. **Review (costs tokens):** Claude reads only what the script prepared and comments on the pull request.

The first phase exists so you pay for tokens only when there is something worth reviewing.

## Where it fits

| Workflow | When it runs | Purpose |
| --- | --- | --- |
| `ci.yml` | On every push and pull request | Runs Ruff, mypy and pytest; this is the gate that counts |
| `claude-review.yml` (this guide) | When a pull request gets reviewable changes | Comments on bugs, security issues and missing tests |
| `claude.yml` | When someone writes `@claude` | Answers questions and changes code on request |
| `claude-gate.yml` | On every pull request | Passes or fails a risk check ([guide](claude-gate-guide.md)) |
| `claude-ci-doctor.yml` | When `ci.yml` fails on a pull request | Explains the failure in a comment ([guide](claude-ci-doctor-guide.md)) |

The review does not repeat the work of `ci.yml`: it does not run linters or the full test suite.

The usual cycle in this repository:

1. You open an issue that mentions `@claude`. `claude.yml` implements it, runs the checks and opens a pull request. If the issue is unclear, Claude asks a question and changes nothing: answer it in a comment that mentions `@claude`.
2. The pull request starts `ci.yml` and this review.
3. To fix what the review found, comment `@claude <what to change>` on the pull request. Claude pushes commits, and the review checks only those commits.
4. You merge when CI passes and the review has nothing left to fix.

## How it works

1. A pull request is opened, reopened, marked ready for review, or gets new commits, by a person or by Claude through `claude.yml`.
2. GitHub checks the trigger filters and the job conditions. If any fails, nothing runs.
3. The **Prepare diff** step finds the last commit Claude reviewed and writes the diff to review to `pr-review.diff`.
4. If there is nothing worth a review, the step stops the job there, and no tokens are spent.
5. Otherwise, uv installs the project, and Claude reviews the diff.
6. Claude posts one inline comment per problem and a single summary comment. The summary records the reviewed commit for the next run.

## The file, section by section

### Triggers (`on:`)

```yaml
types: [opened, synchronize, reopened, ready_for_review]
```

| Event | Meaning |
| --- | --- |
| `opened` | Someone opens the pull request |
| `synchronize` | Someone pushes new commits to the pull request |
| `reopened` | A closed pull request is reopened |
| `ready_for_review` | A draft pull request is marked ready for review |

`paths:` is the first filter. If a pull request only changes `README.md` or `docs/`, the workflow does not start. It runs only when code (`src/`, `tests/`) or configuration (`pyproject.toml`, `.pre-commit-config.yaml`, `.github/`) changes.

### Permissions and concurrency

- `permissions: {}`: the workflow can do nothing by default. The job then requests only what it needs.
- `concurrency`: only **one review at a time per pull request**. If you push three times while Claude is reviewing:
  - the running review is **not canceled**, because canceling it would waste the tokens already spent;
  - the new pushes collapse into **one** queued run, which starts when the current one ends.

### Global environment variables

- `UV_FROZEN: "1"`: uv uses `uv.lock` as is and never re-resolves versions (same as `ci.yml`).
- `NO_COLOR: "1"`: commands print no colors. Color codes are invisible characters (`\x1b[32m`...) that Claude would read as tokens without getting any value from them.

### Job conditions (`if:`)

Before GitHub assigns a runner, it checks four conditions. If any fails, the job does not run:

1. `!draft`: the pull request is not a draft.
2. `head.repo.full_name == github.repository`: the pull request does not come from a fork. Forks have no access to the secrets, so the review would fail anyway.
3. `sender.type != 'Bot' || sender.login == 'claude[bot]'`: a person or Claude triggered the event. Other bots, such as Dependabot, are skipped, because their runs get no secrets. Claude is let through so that the pull requests it opens from issues, and the commits it pushes, are reviewed too.
4. No `skip-claude-review` label: this label is your switch to turn the review off for one pull request.

### Job permissions

| Permission | Purpose |
| --- | --- |
| `contents: read` | Read the code |
| `pull-requests: write` | Post comments on the pull request |
| `issues: read` | Read earlier comments to find the last review |
| `id-token: write` | Authenticate as the Claude GitHub App |

### Step 1: checkout

This step downloads the repository with three settings:

- `ref: head.sha`: downloads the **latest commit of the pull request**. By default, GitHub checks out a simulated merge commit with `main`. Line numbers there may not match the diff, and Claude's comments would land on the wrong line.
- `fetch-depth: 0`: downloads the **full history**, because the next step compares against earlier commits.
- `persist-credentials: false`: does not leave the Git token on disk. This job never pushes, so it does not need it.

### Step 2: Prepare diff

This step is the core of the workflow. It is a bash script that uses no AI. Its parts run in this order.

#### The `skip()` function

`skip()` stops the job cleanly. It sets `skip=true`, shows a notice in GitHub and exits **without an error**. The later steps see `skip=true` and do not run, so no tokens are spent.

#### Find the previous review

Every time Claude finishes a review, it leaves a summary comment that ends with an **invisible** line. It is an HTML comment, so GitHub does not display it:

```html
<!-- claude-review a1b2c3d4...   ← the commit it reviewed -->
```

The script reads the comments on the pull request and looks for the latest one that:

- was written by **`claude[bot]`**, so neither a person nor another bot can fake it, and
- contains that marker.

From that comment, it takes two values:

- `comment_id`: the ID of the comment, so Claude can **edit** it later instead of posting a new one.
- `last_sha`: the last commit Claude already reviewed.

#### Choose the files to review

```bash
git diff --name-only "$BASE_SHA...$HEAD_SHA" -- src tests pyproject.toml ...
```

This command lists the files the pull request changes, **limited to the reviewable paths** in `REVIEW_PATHS`. If the list is empty (for example, the pull request only changes docs), the script calls `skip`.

#### Choose a full or an incremental review

```text
Is there a previous review AND is its commit still in the branch history?
 ├─ Yes → Is it the current commit?
 │         ├─ Yes → skip ("already reviewed")
 │         └─ No  → INCREMENTAL: only the changes from last_sha to the current commit
 └─ No  → FULL: the whole pull request (from main to the current commit)
```

The history check matters because of `git push --force`. If someone rewrote the history, the old commit no longer exists in the branch, and the safe choice is to review everything again.

The Git range syntax works like this:

- `A..B` (two dots): the changes between A and B.
- `A...B` (three dots): the changes in B since it branched off A. This ignores what was merged into `main` afterward.

#### Write and measure the diff

1. The script saves the diff to `pr-review.diff`, the file Claude reads. `--unified=5` adds five lines of context around each change.
2. If the diff is empty, it calls `skip`.
3. It counts the changed lines (added plus deleted). If there are more than `MAX_CHANGED_LINES` (800), it calls `skip`. A huge diff costs a lot and the review quality drops, so splitting the pull request is the better option.

#### Prepare the summary command

- If a summary comment already exists, Claude **edits** it with `gh api --method PATCH .../comments/<ID>`.
- If this is the first review, Claude **creates** one with `gh pr comment`.

The script also builds `summary_tool`, the permission for **that exact** command. Claude cannot edit other comments or comment on other pull requests.

#### Outputs

The script passes `mode`, `range`, `changed`, `summary_cmd` and `summary_tool` to the later steps. It also writes one line to the job summary, which you see in the **Actions** tab.

### Step 3: install uv

This step works as in the other workflows. It installs uv and Python, and `uv sync --locked` creates `.venv` with the exact versions from the lockfile. It runs only if the previous step did not skip.

The environment lets Claude run one specific test when it needs to confirm a bug. It costs runner time, not tokens. On pull requests that Claude opened, the action denies `uv` commands because their author is a bot, so the review there reads the code without running it. `ci.yml` still runs every test on them.

### Step 4: Claude reviews the diff

#### The prompt

The prompt gives Claude five steps:

1. Read `pr-review.diff`. Read the pull request description only if the diff is not enough.
2. Open other files **only to confirm** a problem. Do not explore the repository.
3. Report only **real, verified** problems: bugs, security issues, missing tests and broken rules from `CLAUDE.md`. **No style comments**, because Ruff covers style. **No linters or full test runs**, because `ci.yml` runs them.
4. Post one comment on the affected line per problem, with a severity (**Bug**, **Security**, **Tests** or **Convention**) and a suggested fix. Post at most 8. `confirmed: true` posts each comment immediately and skips an extra classification step, which would also cost tokens.
5. Post one short summary comment that **ends with the invisible marker**. The **Prepare diff** step finds that marker on the next push.

#### Limits in `claude_args`

| Flag | What it does |
| --- | --- |
| `--model sonnet` | Good balance between quality and cost |
| `--max-turns 30` | Maximum number of steps Claude can take |
| `--max-budget-usd 1.00` | Spending cap per run; it can overshoot a little |
| `--permission-mode dontAsk` | Denies anything that is not in the allowed list |
| `--allowedTools` | The allowed list: read files, comment on lines, run `gh pr view`, run one targeted pytest and run the summary command. **Claude cannot edit code.** |

#### `allowed_bots`

The action fails any run that a bot starts ("Workflow initiated by non-human actor") unless the bot is in `allowed_bots`. The workflow lists only `claude[bot]`, the same bot that the job conditions let through. Never set it to `'*'`: that would let any GitHub App start a review.

## Example: one pull request over time

| Moment | What happens | Spends tokens? |
| --- | --- | --- |
| You open the pull request with 2 commits | No marker, so the review is **full**. Claude reviews everything and leaves a summary with the marker of commit 2 | Yes |
| You push commit 3 | The script finds the marker of commit 2, so the review is **incremental** and covers commit 3 only. Claude **edits** the same summary | Yes, fewer |
| You push a change to `README.md` only | `paths:` filters it out, and the workflow does not start | No |
| Claude pushes commit 4 (through `@claude`) | Claude's events are reviewed too: **incremental**, commit 4 only | Yes, fewer |
| You push commit 5 | Incremental from the marker (commit 4), so it reviews commit 5 only | Yes, fewer |
| You run `git push --force` | The marker is no longer in the history, so the review is **full** again | Yes |
| You add the `skip-claude-review` label | The workflow no longer runs on that pull request | No |

## Day-to-day use

| You want to | Do this |
| --- | --- |
| Turn off the review for one pull request | Add the `skip-claude-review` label |
| Force a full review again | Delete Claude's summary comment and push a commit |
| Ask Claude something about the pull request | Comment `@claude <your question>`; `claude.yml` handles it |
| See why a run was skipped | Open the run in the **Actions** tab and read the notice or the job summary |

## Notes for this repository

- **Create the label first.** The `skip-claude-review` label must exist in the repository before anyone can add it to a pull request.
- **Pull requests that Claude opens are reviewed too.** When `claude.yml` turns an issue into a pull request, this review runs on it as on any other, in a separate run that does not share the context in which Claude wrote the code. The two workflows cannot trigger each other in a loop: the review only posts comments, and `claude.yml` ignores comments written by bots.
- **Skipped `Claude` runs are expected.** Every comment, including Claude's own replies and this review's comments, starts a `claude.yml` run. Its job is skipped unless a person wrote `@claude`.
- **Keep the paths in sync.** `paths:` under `on:` and `REVIEW_PATHS` in **Prepare diff** list the same paths. If you change one, change the other.
- **Reviews are in English.** To change the language, edit the `Write in English` line in the prompt.


```txt
  Revisa el pull request #${{ github.event.pull_request.number }} en ${{ github.repository }}.
  Modo de revisión: ${{ steps.diff.outputs.mode }} (${{ steps.diff.outputs.range }}, ${{ steps.diff.outputs.changed }} líneas modificadas).

  El diff a revisar está en `pr-review.diff`, en la raíz del repositorio. La documentación, los archivos Markdown y uv.lock ya se han excluido.
  En modo incremental, el diff contiene solo los commits subidos desde tu última revisión: los cambios anteriores ya fueron revisados, no vuelvas a comentarlos.
  El árbol de trabajo es el head del PR, así que los números de línea de los archivos coinciden con el diff.

  1. Lee `pr-review.diff`. Ejecuta `gh pr view ${{ github.event.pull_request.number }} --json title,body` solo si el diff no deja clara la intención.
  2. Abre otros archivos únicamente para confirmar un problema sospechado (quienes llaman al código, el módulo bajo prueba). No explores el repositorio y no leas docs/.
  3. Reporta solo problemas reales que hayas verificado: errores de lógica, casos límite sin manejar, problemas de seguridad, pruebas faltantes para el comportamiento nuevo y reglas incumplidas de CLAUDE.md (type hints, docstrings, excepciones ante entradas inválidas).
      No comentes sobre estilo ni formato, y no ejecutes linters ni la suite completa de pruebas: ci.yml ya lo hace. Si ejecutar código es la única forma de confirmar un bug, ejecuta una sola prueba existente: `uv run pytest --no-cov -q <path>::<test>`.
  4. Publica cada problema como comentario en línea sobre la línea afectada con mcp__github_inline_comment__create_inline_comment, pasando confirmed: true.
      Empieza con la severidad en negrita (**Bug**, **Security**, **Tests** o **Convention**), explica en un máximo de tres frases y propón una solución, como bloque ```suggestion cuando quepa en pocas líneas.
      Publica como máximo 8 comentarios en línea. Si encuentras más, conserva los más graves y enumera el resto en el resumen.
  5. Termina con exactamente un comentario de resumen, usando este comando: ${{ steps.diff.outputs.summary_cmd }}
      Que sea breve: un veredicto en una línea, el número de problemas por severidad y un máximo de 5 viñetas. Si no encontraste nada, dilo en una sola línea.
      El cuerpo debe terminar con esta línea exacta, que registra lo que se revisó:
      <!-- claude-review ${{ github.event.pull_request.head.sha }} -->

  Escribe en inglés. No respondas con texto de revisión fuera de estos comentarios de GitHub.

```
