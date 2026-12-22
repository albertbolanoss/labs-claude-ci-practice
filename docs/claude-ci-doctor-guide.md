# Claude CI doctor: a first-time guide

This guide explains what `.github/workflows/claude-ci-doctor.yml` does, step by step. When `ci.yml` fails on a pull request, the doctor reads the failed logs and comments on the pull request with the cause and the fix. It adapts Lab 5 of the original practice guide (the previous `README.md`, in Spanish; read it with `git show 4985f56:README.md`) to this repository: a uv project that accepts a Claude API key or a Claude subscription token.

## Goal

A red CI check tells you *that* something failed. The doctor tells you *what* failed, *why*, and *what to run*, usually a minute or two later, in a comment on the pull request.

It follows the same split as the gate:

1. **Claude diagnoses.** It reads the logs of the failed steps and answers with JSON: the failed step, a category, the cause, the fix, local commands and its confidence. It has no tools: it cannot run anything, edit anything or post anything.
2. **Code decides.** `ci/doctor.py`, which has tests, does everything else. It compacts the logs before Claude reads them, writes the comment, and decides whether to re-run the failed jobs.

The doctor explains; it does not fix. The fix stays one comment away: `@claude fix the CI failure described above` hands the work to `claude.yml`.

## Where it fits

| Workflow | When it runs | Purpose | What Claude can do |
| --- | --- | --- | --- |
| `ci.yml` | Every push and pull request | Runs Ruff, mypy and pytest | No Claude |
| `claude.yml` | Someone writes `@claude` | Implements and fixes on request | Edit code, run checks, commit |
| `claude-review.yml` | A pull request changes code or configuration | Comments on problem lines | Read and comment |
| `claude-gate.yml` | Every pull request | Passes or fails a risk check | Answer with JSON; no tools |
| `claude-ci-doctor.yml` (this guide) | `ci.yml` fails on a pull request | Explains the failure; re-runs it if it was infrastructure | Answer with JSON; no tools |

## The pieces

| File | Role |
| --- | --- |
| `.github/workflows/claude-ci-doctor.yml` | Wires everything together on GitHub |
| `ci/ask.sh` | Calls `claude -p` with every hardening option; shared with the gate |
| `ci/prompts/doctor.md` | Describes the CI steps and what to answer |
| `ci/schemas/doctor.json` | The exact shape of Claude's answer |
| `ci/doctor.py` | Compacts the logs, writes the comment, applies the re-run rule |
| `tests/test_doctor.py` | Tests for all of `ci/doctor.py`, run by `uv run pytest` |

## How it works

```text
ci.yml finishes on a pull request
      │  workflow_run: from the default branch, with secrets
      ▼
 job conditions ──(success, cancelled, push, fork)──► skipped
      │
      ▼
 Prepare logs ──(no pull request, closed, newer commits, no logs)──► skipped, no tokens
      │  gh run view --log-failed  →  uv run ci/doctor.py log
      ▼
 ci/ask.sh ──(no credential, error, no answer)──► job fails, no comment
      │  claude -p, no tools, JSON schema
      ▼
 uv run ci/doctor.py comment  ──►  comment.md + rerun=true|false
      │
      ▼
 Post comment (create it, or replace the doctor's previous one)
      │
      └─ rerun=true ──► gh run rerun --failed (once)
```

## Why `workflow_run`, and what that means for security

`ci.yml` runs on `pull_request`: it runs the pull request's code, and runs for forks get no secrets. That is right for CI, but the doctor needs a Claude secret and permission to comment and re-run.

`workflow_run` provides both. It starts when another workflow (here `CI`) completes, runs the workflow file **from the default branch**, and gets the repository's secrets and a write token, [even when the run that triggered it had neither](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run). That power comes with three rules, and the workflow follows all of them:

1. **Never check out or run pull request code.** The checkout is the default branch, so `ci/ask.sh`, the prompt and `ci/doctor.py` come from `main`. A pull request cannot change the doctor that comments on it (unlike the gate, which runs from the pull request).
2. **Treat the logs as data.** They hold the output of the pull request's code, so they can contain text written to fool Claude. Claude reads them with no tools, the script escapes every word Claude writes, and only known `uv` commands reach the comment.
3. **Only pull requests from this repository.** Anyone can open a pull request from a fork, and each diagnosis uses your Claude plan.

One consequence: **the doctor only runs once this file is on `main`**, because GitHub reads `workflow_run` workflows from the default branch. The same goes for changes to it: a pull request that edits `claude-ci-doctor.yml` or `ci/doctor.py` changes nothing until it is merged.

## The workflow, section by section

### Trigger

```yaml
workflow_run: # zizmor: ignore[dangerous-triggers] ...
  workflows: [CI]
  types: [completed]
```

`CI` is the `name:` of `ci.yml`. If you rename that workflow, change this list too, or the doctor silently stops. `completed` fires for every result; the job conditions keep only failures.

`zizmor` flags `workflow_run` as a dangerous trigger because of the power described above. The `ignore` comment records why it is safe here: no pull request code is checked out or run.

### Permissions and concurrency

| Permission | Purpose |
| --- | --- |
| `contents: read` | Check out `ci/` from the default branch |
| `actions: write` | Read the failed logs and re-run the failed jobs |
| `pull-requests: write` | Post or update the comment |

There is no `id-token: write`: the doctor does not use the Claude GitHub App. It comments as `github-actions[bot]` with the job's own token.

`concurrency` allows one diagnosis at a time per branch, which means per pull request. A newer CI result for the same branch, success or failure, **cancels** a diagnosis still running, because it would be stale. The repository is part of the group key, so a fork whose branch has the same name can never cancel your diagnosis. `claude-review.yml` does the opposite and never cancels, because its comments on an older commit are still useful.

### Job conditions

The job runs only when all three are true:

1. `conclusion == 'failure'`: CI failed. Successes and cancellations are skipped.
2. `event == 'pull_request'`: the CI run was for a pull request, not a push to `main`.
3. `head_repository.full_name == github.repository`: the pull request comes from this repository, not a fork.

Every CI completion still creates a doctor run, which is skipped in seconds when these do not hold. Skipped `Claude CI doctor` runs in the **Actions** tab are expected. Because `workflow_run` gets the repository's secrets whatever started CI, failures on Dependabot pull requests are diagnosed too.

### Job environment

`RUN_ID`, `RUN_ATTEMPT`, `RUN_URL` and `HEAD_SHA` come from the event, through `env`. They never go straight into a `run:` script, so no value can be executed as code.

### Step 1: checkout

Checks out the default branch, the default for `workflow_run`. `persist-credentials: false` leaves no Git token on disk: the job never pushes.

### Step 2: install uv

The same pinned `astral-sh/setup-uv` as the other workflows, with no cache. `ci/doctor.py` is a uv script with a PEP 723 header, so `uv run` gives it the Python from `.python-version` and installs nothing else. There is no `UV_FROZEN`, for the same reason as in the gate: the project is never installed.

### Step 3: Prepare logs

Free checks, no tokens:

1. **Find the pull request.** It reads the number from the event file (`$GITHUB_EVENT_PATH`) with `jq`. A run linked to no pull request is skipped. The workflow does not use `pull_requests[0]` in `${{ }}` expressions: GitHub accepts that, but the VS Code extension cannot check it and reports a warning.
2. **Skip stale failures.** `gh pr view` checks that the pull request is still open and still points to the commit CI tested. If it got new commits, their CI run will report, and this diagnosis would be about old code.
3. **Download the failed logs.** `gh run view --attempt N --log-failed` returns only the logs of failed steps, for this attempt.
4. **Compact them.** `uv run ci/doctor.py log` makes them cheaper to read without losing information:

| Removed | Why |
| --- | --- |
| Job and step names repeated on every line | Written once, as a `=== job / step` header per section |
| The timestamp on every line, and the byte order mark GitHub adds | Claude does not need them |
| Color codes, if any | Invisible characters that cost tokens |
| `##[endgroup]` lines | They carry no information |
| Everything before the last 100,000 characters | The end of a log holds the error; a `[earlier log lines omitted]` line marks the cut |

A real pytest failure of this project, in the format `gh` returns, went from 4,243 to 1,796 bytes. If nothing is left, the step skips.

### Step 4: install Claude Code

The same pinned `npm install` as the gate. Claude Code is distributed through npm, and uv cannot install it.

### Step 5: Diagnose

```bash
bash ci/ask.sh ci/prompts/doctor.md ci/schemas/doctor.json < failed.log > diagnosis.json
```

Both secrets reach this step, as in `claude.yml` and `claude-review.yml`. A secret that does not exist arrives as an empty variable, and `ci/ask.sh` drops empty credentials before calling Claude. If neither secret exists, the step fails with a clear message.

`ci/ask.sh` is the script the gate uses: no tools, an empty working folder, a JSON schema, a budget cap, and fail-closed when the answer is missing. The [gate guide](claude-gate-guide.md#step-4-analyze-ciasksh) explains every flag.

### Step 6: Write comment

`uv run ci/doctor.py comment diagnosis.json comment.md`:

1. **Validates the answer again**, and does not trust the schema: an unknown category or a confidence outside 0–1 fails the step, and no comment is posted.
2. **Applies the re-run rule** (see [The re-run rule](#the-re-run-rule)) and writes `rerun=true` or `rerun=false` to the step outputs.
3. **Writes the comment.** Every text from Claude is put on one line, cut to 800 characters, and has its Markdown characters escaped. A zero-width space after each `@` stops mentions, so a log cannot make the bot notify anyone. Commands are kept only when they start with a known form (`uv lock`, `uv sync`, `uv run ruff`, `uv run mypy`, `uv run pytest`, `uv run pre-commit run`) and contain no shell syntax (`;`, `&`, `|`, `$`, backticks, `<`, `>`, `\`), at most three. A `curl ... | sh` planted in a log never reaches the comment.
4. **Copies the comment to the job summary.**

The comment's last line depends on the category, so it never suggests something that cannot work:

| Category | Last line of the comment |
| --- | --- |
| `lint`, `format`, `types`, `tests`, `coverage` | Fix it, or comment `@claude fix the CI failure described above` |
| `lockfile` | Run `uv lock` and commit `uv.lock`: `claude.yml` cannot run `uv lock` |
| `infrastructure` | The jobs were re-run, or why they were not |
| `unknown` | Open the failed run for the full logs |

### Step 7: Post comment

The doctor keeps **one comment per pull request** and replaces its content on each new failure, like the review's summary comment. It finds its previous comment by two facts together: the author is `github-actions[bot]`, and the body starts with `<!-- claude-ci-doctor -->`. The marker is the comment's fixed first line, and Claude's text comes later with `<`, `!` and `>` escaped, so nobody can plant that marker. Both cases use `gh api`: a `PATCH` to replace, a `POST` to create.

Comments made with the job's token **never start other workflows**. That is GitHub's rule for its own token, and `claude.yml` also ignores bots. The doctor can mention `@claude` in a hint without triggering it.

### Step 8: Re-run failed jobs

Runs only when step 6 wrote `rerun=true`: `gh run rerun "$RUN_ID" --failed`. Only the failed jobs run again.

It cannot loop. The rule allows a re-run on attempt 1 only. If the re-run fails again and the doctor runs for attempt 2, it only comments.

## The prompt and the schema

`ci/prompts/doctor.md` gives Claude the map of `ci.yml`: each step, what makes it fail, its category and the local `uv` command that reproduces it. It also states when `infrastructure` applies (network, rate limits, runner or GitHub problems) and when it never does (a failing test, lint, type or lockfile error, even one that looks random). The logs are untrusted data, and the answer is plain text.

`ci/schemas/doctor.json` fixes the shape. This is a real answer, for a pull request that made `dividir` return `0.0` instead of raising:

```json
{
  "failed_step": "uv run pytest",
  "category": "tests",
  "summary": "The test test_dividir_by_zero failed because dividing by zero did not raise the expected ZeroDivisionError.",
  "cause": "tests/test_calculadora.py:41, in test_dividir_by_zero: \"Failed: DID NOT RAISE ZeroDivisionError\". ...",
  "fix": "Check the divide function exercised by test_dividir_by_zero and make it raise ZeroDivisionError for a zero divisor again. If the new behavior is intentional, update the test at tests/test_calculadora.py:41 to match it.",
  "commands": ["uv run pytest tests/test_calculadora.py::test_dividir_by_zero", "uv run pytest"],
  "confidence": 0.9
}
```

## The re-run rule

| `category` | `confidence` | Attempt | Result |
| --- | --- | --- | --- |
| `infrastructure` | 0.8 or more | 1 | Re-run the failed jobs once |
| `infrastructure` | 0.8 or more | 2 or later | Comment only: it already got its re-run |
| `infrastructure` | Below 0.8 | Any | Comment only: not sure enough |
| Anything else | Any | Any | Comment only: a code problem is never re-run |

The rule is strict on purpose. Re-running a code failure wastes CI minutes and hides flaky tests. A real network outage gets one more chance, and a second failure shows it was not a blip. The constants live at the top of `ci/doctor.py`, and the tests in `tests/test_doctor.py` pin them down.

## The comment

The same real answer, as it appears on the pull request:

> ## Claude CI doctor
>
> **CI failed at** uv run pytest. Category: `tests`, confidence 0.90.
>
> The test test_dividir_by_zero failed because dividing by zero did not raise the expected ZeroDivisionError.
>
> **Cause:** tests/test_calculadora.py:41, in test_dividir_by_zero: "Failed: DID NOT RAISE ZeroDivisionError". ...
>
> **Fix:** Check the divide function exercised by test_dividir_by_zero and make it raise ZeroDivisionError for a zero divisor again. ...
>
> Check it locally:
>
> ```bash
> uv run pytest tests/test_calculadora.py::test_dividir_by_zero
> uv run pytest
> ```
>
> **Next:** fix it, or comment `@claude fix the CI failure described above` on this pull request.
>
> <sub>failed run (a link to the run), commit `0123456`, attempt 1</sub>

## Credentials: API key or subscription

Like `claude.yml` and `claude-review.yml`, the doctor accepts either secret. Store **only one**:

| Secret | What it is | How to create it |
| --- | --- | --- |
| `CLAUDE_CODE_OAUTH_TOKEN` | Your Claude subscription (Pro or higher); lasts one year | `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN` |
| `ANTHROPIC_API_KEY` | A Console API key, billed per token | Create it in Console, then `gh secret set ANTHROPIC_API_KEY` |

- **If both exist, the API key wins.** That is Claude Code's precedence, so the runs would be billed to Console.
- **`--bare` is not used**, because it ignores the subscription token. `ci/ask.sh` isolates Claude another way (see the gate guide).
- **The gate is the exception:** `claude-gate.yml` accepts only the subscription token, a choice made when it was set up. The doctor follows the other two workflows.

## What "compatible with uv" means here

- **The prompt knows the uv workflow.** It maps each `ci.yml` step to a local `uv` command, and a stale lockfile gets its own category with `uv lock` as the fix.
- **The decision code is a uv script.** `ci/doctor.py` runs with `uv run` on the project's Python, Ruff checks it, and `uv run pytest` covers it with tests.
- **Only uv commands reach the comment.** The script drops everything else.
- **The same toolchain as the other workflows:** `setup-uv` pinned by SHA, and no `UV_FROZEN` because nothing is installed. npm only installs the Claude Code CLI.

## Living with the other workflows

| Possible conflict | Why it does not happen |
| --- | --- |
| The doctor's comment triggers `claude.yml` | Comments made with the job's token start no workflow runs, and `claude.yml` ignores bots anyway |
| Text from the logs plants the review's marker (`<!-- claude-review SHA -->`) so that the review skips commits | The doctor escapes `<` and `>`. Also, `claude-review.yml` now trusts that marker only in comments by `claude[bot]`; before, any bot counted |
| Someone plants the doctor's marker | The doctor only edits comments by `github-actions[bot]` that start with it |
| Re-runs loop | A re-run happens on attempt 1 only |
| Runs cancel each other across workflows | Each workflow has its own concurrency prefix: `ci-`, `claude-`, `claude-review-`, `claude-gate-`, `claude-ci-doctor-` |
| The doctor suggests a fix `claude.yml` cannot apply | For lockfile failures it tells a person to run `uv lock`, which `claude.yml` is not allowed to run |
| `claude.yml` edits the doctor | It cannot: `ci/` and `.github/` are protected paths (see the [assistant guide](claude-assistant-guide.md#protected-paths)) |
| The gate flags the doctor's pull request | Expected: the gate's prompt reports changes to `ci/` and to `workflow_run` workflows. Read the findings |
| Sharing `ci/ask.sh` with the gate | It stays generic; dropping empty credentials changes nothing for the gate, which passes only the subscription token |

## Changes from the original lab

| Lab 5 | Here | Why |
| --- | --- | --- |
| No `name:` | `name: Claude CI doctor` | Readable in the Actions tab |
| Checkout and Claude Code install left "as in lab 4" | Written out, pinned like the other workflows | The lab only sketched them |
| `tail -c 200000` on the raw log | Compacted by `ci/doctor.py`, last 100,000 characters | Fewer tokens, same information |
| `ci/comentar_ci.sh` in bash | `ci/doctor.py` (uv script with tests) plus two `gh` steps | The rule is code with tests |
| "Re-run if it looks intermittent" | Re-run only `infrastructure` with confidence of at least 0.8, first attempt | A rule you can read and test |
| A new comment on every failure | One comment, replaced each time | Less noise on the pull request |
| `pull_requests[0]` in `${{ }}` | The event file, read with `jq` | No editor warnings, and the number is validated |
| Diagnoses stale runs | Skips closed pull requests and outdated commits | No tokens spent on old code |
| Spanish names | English names | Same language as the rest of the code |

| Lab 5 name | Here |
| --- | --- |
| `ci/preguntar.sh` | `ci/ask.sh` |
| `ci/prompts/diagnostico.md` | `ci/prompts/doctor.md` |
| `ci/esquemas/diagnostico.json` | `ci/schemas/doctor.json` |
| `ci/comentar_ci.sh` | `ci/doctor.py comment` and the **Post comment** step |
| Job `diagnosticar` | Job `diagnose` |
| `INTENTO`, `PR` | `RUN_ATTEMPT`, the `pr_number` output |

## Try it in your terminal

Both scripts run on your machine (on Windows, in Git Bash). `ci/ask.sh` uses your local `claude` configuration. If that configuration points to another provider, such as Amazon Bedrock, the call is billed there: choose the configuration with `CLAUDE_CONFIG_DIR`.

```bash
gh run view <run-id> --log-failed > raw.log
uv run ci/doctor.py log raw.log failed.log
bash ci/ask.sh ci/prompts/doctor.md ci/schemas/doctor.json < failed.log > diagnosis.json
RUN_ATTEMPT=1 uv run ci/doctor.py comment diagnosis.json comment.md
cat comment.md
```

To see it on GitHub once the workflow is on `main`, break something on purpose in a pull request:

```bash
git switch -c try-ci-doctor
# edit src/labs_claude_ci_practice/calculadora.py: make dividir return 0.0 instead of raising
git commit -am "Break dividir on purpose"
git push -u origin try-ci-doctor
gh pr create --fill
gh run watch
```

A minute or two after `CI` fails, the pull request gets the doctor's comment. Close the pull request and delete the branch when you are done.

## Example: one pull request over time

| Moment | What happens | Spends tokens? |
| --- | --- | --- |
| CI passes | The doctor's job is skipped | No |
| CI fails on a test | Diagnosis; the comment explains the failure and suggests `@claude fix ...` | Yes |
| You push a fix while the doctor is running | The new CI result cancels the running diagnosis | No more |
| CI fails again on the new commit | The same comment is replaced with the new diagnosis | Yes |
| CI fails because PyPI returned HTTP 503 | `infrastructure`, confidence 0.9, attempt 1: comment, then the failed jobs are re-run | Yes |
| The re-run fails again | Attempt 2: comment only | Yes |
| CI fails, and you push again before the doctor starts | The pull request moved on: skipped | No |
| CI fails on a pull request from a fork | Skipped | No |

## Day-to-day use

| You want to | Do this |
| --- | --- |
| Know why CI failed | Read the doctor's comment on the pull request |
| Let Claude fix it | Comment `@claude fix the CI failure described above` |
| Fix a stale lockfile | `uv lock`, then commit `uv.lock` |
| Re-run a failure yourself | **Re-run failed jobs** on the run page, or `gh run rerun <run-id> --failed` |
| See every diagnosis, including skipped ones | The **Actions** tab, workflow **Claude CI doctor** |
| Change the re-run rule | Edit the constants in `ci/doctor.py`, update `tests/test_doctor.py`, run `uv run pytest` |

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| The doctor never runs | The workflow is not on `main` yet, or `ci.yml`'s `name:` is no longer `CI` | Merge it; keep `workflows: [CI]` in sync |
| The doctor's runs are all skipped | CI passed, was canceled, ran for a push, or the pull request comes from a fork | Expected |
| "has newer commits; their CI run will report" | You pushed after the failure | Expected: the next CI run decides |
| "No Claude credential" | Neither secret exists | `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN` |
| `ask.sh:` errors (authentication, limits, no `structured_output`) | The same causes as in the gate | See the [gate guide's troubleshooting](claude-gate-guide.md#troubleshooting) |
| "Invalid diagnosis from Claude" | The answer broke a rule of the script | Rerun; if it repeats, tighten the prompt |
| `Resource not accessible by integration` | A permission is missing in the job | Compare the job's `permissions` with this guide |
| No re-run after an infrastructure failure | Confidence below 0.8, or it was not the first attempt | Re-run it yourself if you agree it was transient |

## Security notes

- **Secrets and write access on every failed pull request.** `workflow_run` gives it both, which is why it never touches pull request code. Keep it that way: never add a checkout of the pull request's head, and never run a script that comes from it. The official [CI auto-fix example](https://github.com/anthropics/claude-code-action/blob/main/examples/ci-failure-auto-fix.yml) does run pull request code with write access, and is safe only when you trust everyone who can push branches.
- **The logs are attacker-controlled text.** They can try to steer Claude. The worst outcome is a wrong diagnosis, because Claude has no tools, its text is escaped, mentions are disarmed, and only known `uv` commands survive.
- **Forks are skipped**, for cost and for abuse: a stranger cannot spend your Claude plan, or make the bot post text they shaped.
- **Versions are pinned**: Claude Code `2.1.345`, and the actions by commit SHA.

## Check your understanding

<details>
<summary>1. Why does the doctor use <code>workflow_run</code> instead of <code>pull_request</code>?</summary>

It needs a Claude secret and write access (to comment and re-run). `workflow_run` runs from the default branch with both, even for pull requests whose own runs had neither. The price is that it must never run pull request code.
</details>

<details>
<summary>2. Can a pull request change what the doctor says about it by editing <code>ci/doctor.py</code>?</summary>

No. The doctor checks out the default branch, so it runs `main`'s `ci/doctor.py`. The edit only takes effect after the pull request is merged. This is the opposite of the gate, which runs from the pull request.
</details>

<details>
<summary>3. Claude says a failing test is <code>infrastructure</code> with confidence 0.95. What happens?</summary>

On attempt 1, the script re-runs the failed jobs once, because the rule trusts the category. If the test fails again, attempt 2 only comments. The prompt says a failing test is never `infrastructure`, and the attempt limit caps the cost of that mistake at one CI run.
</details>

<details>
<summary>4. Why can the doctor's comment mention <code>@claude</code> without starting <code>claude.yml</code>?</summary>

Comments made with the job's own token start no workflow runs, and `claude.yml` also skips comments written by bots. The hint is for a person to copy.
</details>

<details>
<summary>5. Why did <code>claude-review.yml</code> change in this work?</summary>

It used to accept its `<!-- claude-review SHA -->` marker from any bot. With the doctor, another bot now comments on pull requests, so the review now trusts only `claude[bot]`. This is defense in depth: the doctor already escapes `<` and `>`.
</details>

<details>
<summary>6. Why are only some commands shown in the comment?</summary>

Commands come from Claude, and Claude read logs that an attacker may control. The script keeps only known `uv` commands without shell syntax, so a planted `curl ... | sh` never looks like advice from your CI.
</details>
