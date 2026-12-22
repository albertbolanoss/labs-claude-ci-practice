# labs-claude-ci-practice

[![CI](https://github.com/albertbolanoss/labs-claude-ci-practice/actions/workflows/ci.yml/badge.svg)](https://github.com/albertbolanoss/labs-claude-ci-practice/actions/workflows/ci.yml)

A small, typed Python package used to practice continuous integration with [Claude Code](https://code.claude.com) in GitHub Actions.

The code is simple on purpose: the interest is in the pipeline around it.

- **Deterministic checks** on every change: Ruff, mypy, pytest with coverage, pre-commit and Dependabot.
- **Four Claude workflows**: an assistant you call with `@claude`, an automatic pull request review, a gate that can block risky merges, and a CI doctor that explains failed checks.

## Contents

- [What's inside](#whats-inside)
- [Requirements](#requirements)
- [Install and run](#install-and-run)
- [Development](#development)
- [Project layout](#project-layout)
- [Set up Claude Code in GitHub Actions](#set-up-claude-code-in-github-actions)
- [Everyday use](#everyday-use)
- [Usage and costs](#usage-and-costs)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)

## What's inside

### The package

`labs_claude_ci_practice` targets Python 3.14, ships type hints (`py.typed`) and raises a specific exception on invalid input.

| Module | Functions |
| --- | --- |
| `calculadora` | `sumar`, `restar`, `multiplicar`, `dividir` (raises `ZeroDivisionError` when dividing by 0) |
| `estadisticas` | `media`, `mediana`, `moda`, `varianza`, `desviacion_estandar`, `minimo`, `maximo`, `rango` (raise `ValueError` on empty data) |

### The workflows

| Workflow | Trigger | What it does |
| --- | --- | --- |
| [`ci.yml`](.github/workflows/ci.yml) | Every push to `main` and every pull request | Runs Ruff, mypy and pytest (coverage of at least 90%) |
| [`claude.yml`](.github/workflows/claude.yml) | `@claude` in an issue, a pull request comment or a review | Claude answers, changes code, runs the checks, commits and opens a pull request |
| [`claude-review.yml`](.github/workflows/claude-review.yml) | A pull request that changes code or configuration | Claude reviews the diff, comments on problem lines and keeps one summary comment |
| [`claude-gate.yml`](.github/workflows/claude-gate.yml) | Every pull request | Claude rates the risk of the diff; a tested script passes or fails the check |
| [`claude-ci-doctor.yml`](.github/workflows/claude-ci-doctor.yml) | `ci.yml` fails on a pull request | Claude reads the failed logs; a tested script comments the cause and the fix, and re-runs infrastructure failures once |

Dependabot ([`dependabot.yml`](.github/dependabot.yml)) opens weekly pull requests for Python packages, GitHub Actions and pre-commit hooks.

## Requirements

| Tool | Why | Install |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.14, the dependencies and runs every tool | `winget install astral-sh.uv` (Windows) or `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| [Git](https://git-scm.com) | Version control | Already installed on most systems |
| [GitHub CLI](https://cli.github.com) (`gh`) | Secrets, labels, variables, issues and runs from the terminal | `winget install GitHub.cli` or see the site |
| [Claude Code](https://code.claude.com) (`claude`) | Creates the CI token; lets you test the gate and the CI doctor locally | `npm install -g @anthropic-ai/claude-code` |
| A Claude plan | The workflows authenticate with your subscription (a Console API key also works, except for the gate) | Pro, Max, Ultra, Team or Enterprise |

You don't need to install Python yourself: uv reads `.python-version` (3.14.7) and downloads it.

## Install and run

```bash
git clone https://github.com/albertbolanoss/labs-claude-ci-practice.git
cd labs-claude-ci-practice
uv sync                          # create .venv from uv.lock (project + dev tools)
uv run pre-commit install        # run the checks on every git commit
```

Try the package:

```bash
uv run python -c "from labs_claude_ci_practice.calculadora import dividir; print(dividir(7, 2))"
# 3.5
uv run python -c "from labs_claude_ci_practice.estadisticas import media; print(media([2, 4, 9]))"
# 5.0
```

To use it as a dependency in another uv project (it is not published on PyPI):

```bash
uv add git+https://github.com/albertbolanoss/labs-claude-ci-practice
```

## Development

Run every tool through `uv run`, so it comes from the locked `.venv`:

```bash
uv run pytest                        # tests + coverage (fails under 90%)
uv run pre-commit run --all-files    # file hygiene, Ruff, uv.lock check, mypy
uv run ruff check --fix .            # lint and apply safe fixes
uv run ruff format .                 # format
uv run mypy                          # strict type check
```

pre-commit fixes some problems itself (whitespace, Ruff fixes, formatting) and still exits non-zero so you notice. Run it again: the second run must pass.

To add a dependency, use `uv add <package>` (or `uv add --group dev <tool>`). It updates `pyproject.toml` and `uv.lock` together; commit both.

A change is done when `uv run pytest` and a second `uv run pre-commit run --all-files` both pass. The rules Claude follows are in [`CLAUDE.md`](CLAUDE.md).

## Project layout

```text
.
├── src/labs_claude_ci_practice/   # the package (calculadora, estadisticas)
├── tests/                         # pytest tests, one test_<module>.py per module
├── ci/                            # Claude gate and CI doctor: ask.sh, verdict.py, doctor.py, prompts, schemas
├── docs/                          # guides for each part of the setup
├── .github/
│   ├── dependabot.yml
│   └── workflows/                 # ci, claude, claude-review, claude-gate, claude-ci-doctor
├── CLAUDE.md                      # project rules, loaded by Claude on every run
├── pyproject.toml                 # package metadata and every tool setting
├── uv.lock                        # exact versions; commit it
├── .pre-commit-config.yaml
└── .python-version                # 3.14.7
```

## Set up Claude Code in GitHub Actions

These are the steps that took this repository from plain CI to the Claude workflows. Run them from the repository folder. `gh` acts on the repository of the current folder.

### 1. Sign in to the tools

```bash
gh auth login
gh auth refresh -s workflow   # needed to push files under .github/workflows
claude --version
```

### 2. Create the repository on GitHub

Skip this step if you cloned the repository.

```bash
gh repo create labs-claude-ci-practice --public --source . --push
```

This repository is public: Actions minutes are free and rulesets are available on any plan. With `--private`, both depend on your GitHub plan.

### 3. Install the Claude GitHub App

Open [github.com/apps/claude](https://github.com/apps/claude) and give it access to this repository. The workflows use it to comment, push commits and open pull requests as `claude[bot]`. Pull requests opened by the app trigger `ci.yml`, which a pull request created with the default `GITHUB_TOKEN` would not.

In a repository without workflows yet, running `/install-github-app` inside Claude Code installs the app, stores the secret and opens a pull request with a starter workflow.

### 4. Store the Claude credential

The workflows authenticate with your Claude subscription:

```bash
claude setup-token                      # opens the browser and prints a token
gh secret set CLAUDE_CODE_OAUTH_TOKEN   # paste it when asked; it is never shown
```

- The token lasts **one year**. Put a reminder in your calendar and repeat this step before it expires.
- Store only this secret. `claude.yml`, `claude-review.yml` and `claude-ci-doctor.yml` also accept `ANTHROPIC_API_KEY` (a Console key, billed per token) instead, but when both exist the API key wins and the runs are billed to your Console account. `claude-gate.yml` only uses the subscription token.
- Never write the token in a file of the repository.

### 5. Create the labels

```bash
gh label create skip-claude-review --description "Turn off the automatic Claude review on this pull request"
gh label create dependencies
gh label create python
gh label create github-actions
gh label create pre-commit
```

The first one lets you switch off the review on one pull request. The others are the labels Dependabot puts on its pull requests; if they are missing, it adds a warning to each one.

### 6. Choose the gate mode

```bash
gh variable set GATE_MODE --body report   # the default: shows findings, never blocks
```

Change it to `block` only after you trust the gate (see [Everyday use](#everyday-use)).

### 7. Put the workflows on `main` first

`claude.yml` and `claude-review.yml` use `anthropics/claude-code-action`, which only runs a workflow file that matches the one on the default branch. On a pull request that adds or changes that file, the action skips itself and the job turns green without doing anything. Merge workflow changes first, then test them with another pull request or issue.

`claude-gate.yml` calls the Claude Code CLI directly, so it also runs on the pull request that adds it.

`claude-ci-doctor.yml` runs on `workflow_run`, which GitHub reads only from the default branch: it does nothing until it is on `main`, and changes to it take effect only after they are merged.

### 8. Protect `main`

In **Settings → Rules → Rulesets**, create a ruleset for `main`:

- **Require a pull request before merging.**
- **Require status checks to pass**: add `tests (Python 3.14)` from `ci.yml`. Add `gate` from `claude-gate.yml` once you switch it to `block`.

Without a ruleset, CI and the gate only report: nothing stops a merge.

In **Settings → Code security**, also enable **Dependabot alerts** and **Dependabot security updates**.

### 9. Check the setup

```bash
gh secret list       # CLAUDE_CODE_OAUTH_TOKEN
gh variable list     # GATE_MODE
gh label list        # skip-claude-review and the Dependabot labels
gh workflow list     # CI, Claude, Claude review, Claude gate, Claude CI doctor
```

## Everyday use

### The usual cycle

```text
issue with @claude ──► claude.yml implements it, runs the checks, opens a pull request
                               │
                               ▼
              ci.yml + claude-review.yml + claude-gate.yml run on the pull request
                               │
                               ├─ ci.yml fails ──► claude-ci-doctor.yml comments the cause and the fix
                               │
            "@claude <fix>" ◄──┤ (review comments, the doctor's diagnosis)
                               ▼
                   you merge when everything is green
```

### Ask Claude to implement something

```bash
gh issue create --title "Add potencia to calculadora" \
  --body "@claude add potencia(base, exponente) to calculadora.py with tests"
gh run watch   # follow the run; Claude comments on the issue and opens a pull request
```

If the request is unclear, Claude asks one question and changes nothing. Answer in a comment that mentions `@claude`.

### Work on a pull request

```bash
gh pr comment 12 --body "@claude add a test for exponente 0"   # Claude pushes to the same branch
gh pr checks 12                                                  # status of every check
```

Only people with write access to the repository can trigger `@claude`.

### Review and gate

| You want to | Do this |
| --- | --- |
| Skip the review on one pull request | Add the `skip-claude-review` label |
| Force a full review again | Delete Claude's summary comment and push a commit |
| See what the gate found | Open the run's job summary, or the annotations in **Files changed** |
| Let the gate block risky merges | `gh variable set GATE_MODE --body block`, then require the `gate` check |
| Test the gate on an old pull request | `gh pr diff 12 \| bash ci/ask.sh ci/prompts/gate.md ci/schemas/gate.json > gate.json`, then `uv run ci/verdict.py gate.json` (Git Bash on Windows) |

Roll the gate out in stages: `report` for a couple of weeks while you note which findings were real, then `block`, then make `gate` a required check.

### When CI fails

A minute or two after `ci.yml` fails on a pull request, the CI doctor comments there with the failed step, the cause, the fix and the `uv` commands to check it locally. It keeps one comment per pull request and replaces it on each new failure.

| The failure is | Do this |
| --- | --- |
| In the code (lint, format, types, tests, coverage) | Fix it, or comment `@claude fix the CI failure described above` |
| A stale `uv.lock` | Run `uv lock` and commit `uv.lock` (Claude cannot run it in CI) |
| Infrastructure (network, runner) | Nothing: the doctor re-runs the failed jobs once when it is sure |

### Investigate a run

```bash
gh run list --limit 5
gh run view <run-id> --log-failed
```

## Usage and costs

With `CLAUDE_CODE_OAUTH_TOKEN`, Claude's work counts against your subscription's usage, the same plan you use in your terminal. If you reach its limit, Claude runs fail until it resets. Each workflow caps its runs:

| Workflow | Model | Max turns | Budget cap per run |
| --- | --- | --- | --- |
| `claude.yml` | Sonnet | 30 | USD 1.00 |
| `claude-review.yml` | Sonnet | 30 | USD 1.00 |
| `claude-gate.yml` | Sonnet | 4 | USD 0.50 |
| `claude-ci-doctor.yml` | Sonnet | 4 | USD 0.50 |

The budget cap is Claude Code's own cost estimate, a safety limit per run rather than a bill. Other savings built into the workflows:

- The review skips drafts, documentation-only changes and diffs over 800 lines, and after the first run only reviews new commits.
- The gate skips empty diffs and cancels the run for an older commit when you push.
- The CI doctor runs only when CI fails on a pull request from this repository, skips failures that newer commits replaced, and sends compacted logs (a real test failure cost about USD 0.03).
- Every comment starts a `claude.yml` run, but without `@claude` its job is skipped and uses no runner.

GitHub Actions minutes are free in public repositories. Private repositories use the minutes included in your GitHub plan.

## Security

- Every workflow starts with `permissions: {}` and each job asks only for what it needs.
- Actions are pinned by commit SHA, except `anthropics/claude-code-action@v1`, which follows its `v1` tag. Claude Code in the gate is pinned to an exact version. Dependabot proposes the action updates.
- Pull requests from forks and from Dependabot get no secrets in their own runs, so the review and the gate skip them. A skipped required check counts as passed: review those pull requests yourself.
- In `claude.yml`, Claude may run only `uv run` checks and `gh pr create`, and it can never change files under `.github/` or `ci/`. The review cannot edit code. In the gate and the CI doctor, Claude has no tools at all.
- The CI doctor runs on `workflow_run`, with secrets and write access, from `main`. It never checks out or runs pull request code: it reads the failed logs as data, escapes everything Claude writes, and skips forks.
- Text in issues, comments and diffs can try to give Claude orders (prompt injection). The defense is the permissions above. Claude complements human review; it does not replace it.
- On `pull_request` events, GitHub runs the workflow and `ci/` files **from the pull request**, so a pull request can change the gate that judges it. Claude cannot (see above), but anyone with write access can. Consider a `CODEOWNERS` file for `.github/` and `ci/`, with code-owner review required on `main`.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `git push` is rejected for files under `.github/workflows` | Your `gh` token lacks the `workflow` scope | `gh auth refresh -s workflow`, then push again |
| `@claude` gets no answer | The app is not installed, you lack write access, or the mention is misspelled | Check those three things in that order |
| Claude says it cannot change a file under `.github/` or `ci/` | Those paths are protected in `claude.yml` | Make that change yourself |
| A Claude job is green but did nothing; the log mentions workflow validation | The workflow file is not on `main`, or the pull request changes it | Merge the workflow first, then try another pull request |
| `Not logged in` or an authentication error | The secret is missing or the token expired | `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN` |
| `Could not fetch an OIDC token` | The job lacks `id-token: write` | Add it to the job's `permissions` |
| `Workflow initiated by non-human actor` | A bot triggered the run | Filter it in the job's `if:` or list it in `allowed_bots` |
| `ci.yml` does not run on Claude's commits | `github_token: ${{ secrets.GITHUB_TOKEN }}` was passed to the action | Remove that line so the action uses the Claude app |
| The gate fails with `GATE_MODE is '...'` | The variable has a value other than `report` or `block` | `gh variable set GATE_MODE --body report` |
| The CI doctor never comments | The workflow is not on `main` yet, the pull request comes from a fork, or newer commits replaced the failure | See the [CI doctor guide](docs/claude-ci-doctor-guide.md#troubleshooting) |
| A run fails mentioning a usage limit | Your subscription's limit was reached | Wait for the reset and use **Re-run jobs** |

## Documentation

| Guide | Topic |
| --- | --- |
| [Project setup](docs/project-setup.md) | `pyproject.toml`, Ruff, mypy, pytest, uv vs pip |
| [pre-commit](docs/pre-commit-guide.md) | The hooks that run on `git commit` |
| [Dependabot](docs/dependabot-guide.md) | Automatic update pull requests |
| [Claude assistant](docs/claude-assistant-guide.md) | How `@claude` turns a request into a pull request, and the paths it cannot change |
| [Claude review](docs/claude-review-guide.md) | How the automatic review chooses what to review |
| [Claude gate](docs/claude-gate-guide.md) | How the gate rates risk and decides |
| [Claude CI doctor](docs/claude-ci-doctor-guide.md) | How a failed CI run gets explained, and when it is re-run |

The hands-on lab guide (in Spanish) that this repository was built from was the previous version of this file. Read it with `git show 4985f56:README.md`.
