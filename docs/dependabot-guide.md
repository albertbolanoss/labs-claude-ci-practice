# Dependabot: a first-time guide

This guide explains what `.github/dependabot.yml` is for, how it works and how to use it day to day. It is written for someone setting up Dependabot for the first time. For the short reference, see [Project setup, section 5](project-setup.md#5-githubdependabotyml-automatic-updates).

## Goal

Dependabot is a GitHub bot that **keeps the versions your project uses up to date**. Every week it checks for new versions and, when it finds one, opens a **pull request** with the change. CI runs on that pull request, and you merge only what passes.

Why you need it: this project pins exact versions (`ruff==0.17.8`, `rev: v0.17.8`, actions pinned by SHA, `uv.lock`). Pins make builds reproducible, but versions go stale and you miss security fixes. Dependabot resolves that trade-off: **versions stay pinned, and they change through pull requests you review**.

## How it works

1. GitHub reads `.github/dependabot.yml` **from the default branch (`main`) on GitHub**. A file that is only local, or only on another branch, does nothing.
2. On the configured `schedule`, it checks the registries: PyPI, GitHub releases and the hook repositories.
3. When there is a new version, it creates a branch, edits the files and opens a pull request.
4. CI (`.github/workflows/ci.yml`) runs on that pull request, because it triggers on `pull_request`.
5. You review it and merge it, or close it, or tell Dependabot what to do with a comment.

## The file, section by section

`version: 2` is the format version; it is always 2. Under `updates:` there are **three entries**, one per ecosystem Dependabot watches:

| Ecosystem | What it updates | Commit prefix | Labels |
| --- | --- | --- | --- |
| `uv` | `pyproject.toml` and `uv.lock` (httpx, Ruff, mypy, pytest…) | `deps` | `dependencies`, `python` |
| `github-actions` | The SHAs of `actions/checkout` and `astral-sh/setup-uv` in `ci.yml` | `ci` | `dependencies`, `github-actions` |
| `pre-commit` | The `rev:` values in `.pre-commit-config.yaml` | `chore` | `dependencies`, `pre-commit` |

`directory: "/"` tells Dependabot where to look for the files: the repository root.

### Shared settings

| Setting | Meaning |
| --- | --- |
| `schedule: weekly, monday` | Checks once a week, on Mondays: one weekly batch instead of a daily trickle |
| `cooldown.default-days: 7` | Ignores versions published less than 7 days ago. Most malicious or broken releases are found and pulled within days, so this is cheap supply-chain protection |
| `semver-major-days: 14` (`uv` only) | Major versions, which may break things, wait two weeks |
| `groups` | Bundles several updates into **one** pull request (see below) |
| `open-pull-requests-limit: 5` (`uv` only) | At most 5 open pull requests at a time (5 is also the default) |
| `commit-message.prefix`, `labels` | Make Dependabot pull requests easy to filter |

How `groups` behaves in each entry:

- **`uv`**: the `python-minor-and-patch` group bundles every minor and patch update. **Major updates arrive in separate pull requests**, one per package, so you can review each one.
- **`github-actions`** and **`pre-commit`**: the group has no `update-types` filter, so everything arrives together, majors included.

## Step-by-step setup

### 1. Commit and push to `main`

Dependabot starts working only once `.github/dependabot.yml` is on `main` on GitHub.

### 2. Create the labels

If the labels don't exist, Dependabot adds a warning to its pull requests.

```powershell
gh label create dependencies
gh label create python
gh label create github-actions
gh label create pre-commit
```

### 3. Turn on security alerts

On GitHub, open **Settings → Code security** and enable **Dependabot alerts** and **Dependabot security updates**. They are separate from this file:

- `dependabot.yml` controls scheduled **version** updates.
- Security updates are opened **as soon as** a vulnerability is published, without waiting for Monday.

### 4. Check that it works

Open **Insights → Dependency graph → Dependabot**. Each ecosystem shows its last check. Use **Check for updates** to run it now instead of waiting for Monday.

### 5. Protect `main` (recommended)

Add a branch protection rule (or ruleset) for `main` that requires the CI checks to pass before merging. Without it, CI on a Dependabot pull request only reports; it doesn't block.

## Weekly routine

On Mondays you may get pull requests like these:

- `deps: bump the python-minor-and-patch group with 3 updates`
- `ci: bump the github-actions group ...`
- `chore: bump the pre-commit-hooks group ...`

For each one:

1. Check that **CI is green**.
2. Read the changelog, especially for **major** updates.
3. Merge it. If something breaks, close it or use a command.

Commands you can post as a comment on a Dependabot pull request:

| Comment | Effect |
| --- | --- |
| `@dependabot rebase` | Rebases the pull request on the latest `main` |
| `@dependabot recreate` | Rebuilds the pull request from scratch, discarding edits made to it |
| `@dependabot ignore this major version` | Stops proposing this major version |
| `@dependabot ignore this dependency` | Stops proposing updates for this dependency |

## Notes for this repository

1. **Ruff is pinned in two places.** `pyproject.toml` has `ruff==0.17.8` and `.pre-commit-config.yaml` has `rev: v0.17.8`. Dependabot updates them in **two separate pull requests** (from the `uv` and `pre-commit` ecosystems), which may arrive in different batches. **Merge both** so the local hook and CI use the same version.
2. **Not active until pushed.** Until `.github/dependabot.yml` reaches `main` on GitHub, no pull requests will be opened.
