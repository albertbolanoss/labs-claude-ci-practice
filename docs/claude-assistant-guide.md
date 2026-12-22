# Claude assistant: a first-time guide

This guide explains what `.github/workflows/claude.yml` does: the assistant you call by writing `@claude` in an issue or a pull request. It covers how a request becomes code, the limits Claude works under, and the paths it can never change.

## Goal

You describe a task in plain words. Claude implements it, runs the project's checks, commits and opens a pull request, all on a GitHub runner, so your machine is not involved.

Claude here **acts**: it edits files, runs commands and pushes commits. The workflow's job is to make that safe. Claude may act only when a person with write access asks, only with an approved list of commands, and never on the files that control CI.

## Where it fits

| Workflow | When it runs | What Claude can do |
| --- | --- | --- |
| `claude.yml` (this guide) | Someone writes `@claude` | Edit code, run checks, commit, open a pull request |
| `claude-review.yml` | A pull request changes code or configuration | Read and comment; no edits |
| `claude-gate.yml` | Every pull request | Answer with JSON; no tools at all |
| `claude-ci-doctor.yml` | `ci.yml` fails on a pull request | Answer with JSON; no tools at all |
| `ci.yml` | Every push and pull request | No Claude; Ruff, mypy and pytest |

The pull requests Claude opens go through `ci.yml`, the review and the gate like any other.

## How it works

```text
"@claude ..." in an issue or pull request
      │
      ▼
 job conditions ──(no @claude, or sent by a bot)──► skipped
      │
      ▼
 checkout + uv sync --locked   (same environment as ci.yml)
      │
      ▼
 claude-code-action: Claude reads the thread, edits, runs uv checks
      │
      ├─ from an issue        ──► new branch, commits, gh pr create
      └─ from a pull request  ──► commits to the pull request's branch
      │
      ▼
 Claude updates one comment with its progress and final report
```

## The workflow, section by section

### Triggers (`on:`)

| Event | Fires when |
| --- | --- |
| `issue_comment` | Someone comments on an issue or on a pull request's conversation |
| `pull_request_review_comment` | Someone comments on a line of a pull request's diff |
| `pull_request_review` | Someone submits a pull request review |
| `issues` (`opened`) | Someone opens an issue |

GitHub cannot filter comments by their text before starting a workflow, so every comment creates a run. The job conditions below skip it in seconds when there is no `@claude`.

### Permissions and concurrency

- `permissions: {}` at the top; the job asks for what it needs (next section).
- One run at a time per issue or pull request, and runs are **never canceled** midway, so a half-made commit is never left behind. A second `@claude` waits for the first. Events sent by bots get a concurrency group of their own, so Claude's own replies never cancel a request that is waiting.

### Job conditions (`if:`)

The job runs only when **a person** (not a bot) wrote `@claude` in the comment, review or issue that triggered the event. Ignoring bots also keeps this workflow and `claude-review.yml` from triggering each other.

The action adds its own check: the person must have **write access** to the repository. Anyone else's `@claude` is ignored.

### Job permissions

| Permission | Purpose |
| --- | --- |
| `contents: write` | Create branches and push commits |
| `pull-requests: write` | Comment on and open pull requests |
| `issues: write` | Comment on issues |
| `actions: read` | Read CI results, for example to explain a failing check |
| `id-token: write` | Authenticate as the Claude GitHub App |

### Steps

1. **Checkout** with full history (`fetch-depth: 0`), so Claude can diff and create branches. The Git credential stays on disk because the action pushes with it.
2. **setup-uv** and **`uv sync --locked`**: the same environment as `ci.yml`, so Claude runs the same Ruff, mypy and pytest that CI runs. `UV_FROZEN=1` keeps uv from re-resolving versions.
3. **`anthropics/claude-code-action@v1`** hands the conversation to Claude Code.

### The action's inputs

- `anthropic_api_key` and `claude_code_oauth_token`: set only one secret. This repository uses `CLAUDE_CODE_OAUTH_TOKEN` (your subscription); if `ANTHROPIC_API_KEY` also existed, it would win.
- `additional_permissions: actions: read`: lets Claude read workflow runs and logs.
- `claude_args`: flags for the Claude Code CLI:

| Flag | What it does |
| --- | --- |
| `--model sonnet` | Good balance of quality and usage for small tasks |
| `--max-turns 30` | Upper bound on Claude's steps per run |
| `--max-budget-usd 1.00` | Stops the run when its estimated cost reaches the cap |
| `--permission-mode acceptEdits` | Claude edits files without asking; any command not approved is denied |
| `--allowedTools` | The approved commands: `uv run pre-commit run`, `uv run pytest`, `uv run ruff`, `uv run mypy` and `gh pr create`. Claude cannot merge, approve or close pull requests |
| `--disallowedTools` | Paths Claude's file tools may never change: `ci/` and `.github/` (see [Protected paths](#protected-paths)) |
| `--append-system-prompt` | How to behave in CI: smallest change, ask when unclear, follow the "Definition of done" in `CLAUDE.md`, open the pull request, report results |

Project rules (layout, commands, conventions) live in `CLAUDE.md`, which the action loads on every run. On a pull request, the action takes `CLAUDE.md` and `.claude/` from the base branch, so a pull request cannot change the rules it runs under.

## Protected paths

```yaml
--disallowedTools "Edit(ci/**),Edit(.github/**)"
```

Claude can never create, edit or overwrite a file under `ci/` or `.github/`, whatever the request says.

### Why

Those two folders control CI. `.github/workflows/` holds the workflows, and `ci/` holds the scripts of the merge gate and the CI doctor. For `pull_request` events, GitHub runs the workflows and the gate's scripts **from the pull request**, with secrets in their environment. A pull request that edits `ci/ask.sh` would change the gate that judges it, and could even read the token.

Only people with write access can open such a pull request, and Claude is one of them. The realistic path is prompt injection: text in an issue misleads Claude, Claude edits `ci/ask.sh` in its pull request, and the gate runs that script with the token. The gate found this weakness itself on its first run (see [Hardening after the first run](claude-gate-guide.md#hardening-after-the-first-run)).

### How the rule works

- **A deny rule beats everything.** It wins over `--permission-mode acceptEdits` and over `--allowedTools`. A denied call is refused, and Claude is told so.
- **One `Edit(...)` rule covers both `Edit` and `Write`.** A test run before this change confirmed it: with these two rules, Claude's attempts to `Write` `ci/probe.txt`, `Edit` `ci/ask.sh` and `Write` `.github/workflows/probe.yml` were all denied, while `src/ok.txt` was created normally.
- **Paths are relative to the working folder**, which on the runner is the repository root. `ci/**` means every file under `ci/`, at any depth.
- **The prompt says it too.** `--append-system-prompt` tells Claude that it cannot change those folders and must say so instead of trying. Without that line, Claude would spend turns hitting the rule.

### What it does not cover

- **It is not a sandbox.** The rule stops Claude's file tools. Code that Claude writes and then runs, such as a test run by `uv run pytest`, could still write files. That takes a deliberate effort, and it would show in the pull request.
- **People are not limited by it.** You still change workflows and `ci/` by hand.
- **Other sensitive files are not covered.** `CLAUDE.md` asks Claude not to touch `pyproject.toml` or `uv.lock` unless the task requires it, and `ci.yml` and the uv-lock hook catch broken changes. Blocking them would also block legitimate tasks, such as adding a dependency.

The backstop for all of this is human review. Add a `CODEOWNERS` file that owns `.github/` and `ci/`, and require code-owner review in the ruleset for `main`:

```text
# .github/CODEOWNERS
/.github/ @your-github-user
/ci/      @your-github-user
```

### Why a deny rule and not a hook

A Claude Code `PreToolUse` hook could refuse the same edits, but it needs a script, a settings file and the hook's input format. A deny rule is one declarative line, with the same effect for this case. Hooks are worth it for rules a pattern cannot express, such as "run the tests before stopping".

### Changing the list

Edit `--disallowedTools` in `claude_args`, for example `"Edit(ci/**),Edit(.github/**),Edit(pyproject.toml)"`. The change only takes effect after it reaches `main`: the action runs only a workflow file that matches the default branch.

## Day-to-day use

| You want to | Do this |
| --- | --- |
| Get a task implemented | Open an issue: `gh issue create --title "..." --body "@claude <task, with the expected tests>"` |
| Change a pull request | Comment `@claude <what to change>` on it; Claude pushes to the same branch |
| Ask a question | `@claude <question>`; Claude answers without changing files |
| Follow a run | `gh run watch`, or the link in Claude's comment |
| Fix a failing CI run | Read the [CI doctor's](claude-ci-doctor-guide.md) comment, then comment `@claude fix the CI failure described above` |
| Change a workflow or `ci/` | Do it yourself: Claude will say it cannot |

If a request is ambiguous, or needs dependency or workflow changes, Claude replies with one question and changes nothing. Answer in a comment that mentions `@claude`.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `@claude` gets no answer | The app is not installed, you lack write access, or the mention is misspelled | Check those three things in that order |
| The job is skipped | The comment has no `@claude`, or a bot wrote it | Expected |
| The job is green but Claude did nothing; the log mentions workflow validation | The workflow on the pull request differs from the one on `main` | Merge workflow changes first |
| Claude says it cannot change a file under `.github/` or `ci/` | The protected paths | Make that change yourself |
| Claude stops with the work unfinished | `--max-turns` or `--max-budget-usd` was reached | Split the task, or comment `@claude continue` |
| `Not logged in` or an authentication error | The secret is missing or the token expired | `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN` |

## Check your understanding

<details>
<summary>1. Who can make Claude act, and how is that enforced?</summary>

Only people with write access. The job's `if:` skips bots and comments without `@claude`, and the action ignores mentions from users without write access.
</details>

<details>
<summary>2. Why can Claude not edit <code>ci/</code> when it can edit <code>src/</code>?</summary>

Because `ci/` and `.github/` run with secrets on Claude's own pull requests. If a misled Claude could edit them, it could rewrite the gate that judges its work, or expose the token.
</details>

<details>
<summary>3. Is the deny rule enough on its own?</summary>

No. It blocks Claude's file tools, not code that Claude runs. CODEOWNERS review on `.github/` and `ci/` is what guarantees that no change to CI merges unreviewed.
</details>

<details>
<summary>4. Why are runs never canceled, unlike the gate's?</summary>

A canceled run could leave a half-made commit on a branch. The gate only reads, so canceling an outdated gate run is safe.
</details>
