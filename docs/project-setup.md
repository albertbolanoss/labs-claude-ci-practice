# Project setup: pyproject, Ruff, pre-commit and Dependabot

This guide explains how the project is configured and why. It covers the settings used for production, what each one does, and what changes if you use pip instead of uv.

## The big picture

Four layers check every change, and each one runs the same tools at the same versions:

| Layer | When it runs | File | What it does |
| --- | --- | --- | --- |
| Project definition | Always | `pyproject.toml` | Declares the package, its dependencies and every tool setting |
| Lockfile | On `uv sync` | `uv.lock` | Pins the exact version of every package, including indirect ones |
| pre-commit | On `git commit`, on your machine | `.pre-commit-config.yaml` | Fixes and blocks problems before they reach Git |
| CI | On every push and pull request | `.github/workflows/ci.yml` | Runs the same checks on a clean machine; this is the gate that counts |
| Dependabot | Every Monday, on GitHub | `.github/dependabot.yml` | Opens pull requests to update dependencies, actions and hooks |

The rule behind all of it: **one source of truth per setting.** Tool settings live only in `pyproject.toml`, versions only in `uv.lock`, and pre-commit and CI read from both instead of repeating them.

## Files in this project

```text
.
├── .gitattributes               # forces LF line endings in the repository
├── .gitignore
├── .pre-commit-config.yaml      # hooks that run on git commit
├── .python-version              # Python version uv uses locally (3.14.7)
├── pyproject.toml               # package metadata + tool settings
├── uv.lock                      # exact versions (commit this file)
├── .github/
│   ├── dependabot.yml           # automatic update pull requests
│   └── workflows/ci.yml         # CI pipeline
├── src/labs_claude_ci_practice/
│   ├── __init__.py
│   ├── calculadora.py
│   └── py.typed                 # tells type checkers the package ships types
└── tests/
    └── test_calculadora.py
```

## Daily commands

```bash
uv sync                               # create/update .venv from uv.lock
uv run pre-commit install             # once per clone: enable the git hook
uv run pytest                         # tests + coverage
uv run ruff check --fix .             # lint and apply safe fixes
uv run ruff format .                  # format
uv run mypy                           # type check
uv run pre-commit run --all-files     # every hook on every file

uv add httpx                          # add a runtime dependency
uv add --group dev some-tool          # add a development dependency
uv lock --upgrade-package ruff        # upgrade one package
```

`uv run` executes a command inside the project's virtual environment, so you never need to activate `.venv`.

## 1. `pyproject.toml`

`pyproject.toml` is the standard file (PEP 518, 621 and 735) that describes a Python project. Modern tools read their settings from it, so you don't need `setup.py`, `setup.cfg`, `requirements.txt`, `pytest.ini`, `.coveragerc` or `mypy.ini`.

### `[build-system]`

```toml
requires = ["hatchling>=1.27"]
build-backend = "hatchling.build"
```

This section says which tool turns the source into an installable package (a wheel). Hatchling finds the code in `src/labs_claude_ci_practice/` on its own. The **src layout** (code under `src/`) makes tests import the installed package rather than the folder next to them, so packaging mistakes show up in tests and not in production.

### `[project]`

| Key | Value | Why |
| --- | --- | --- |
| `requires-python` | `>=3.14` | The oldest Python you support. Ruff also reads it to choose which modern syntax to suggest |
| `classifiers` | Python 3.14, `Typing :: Typed` | Metadata shown on PyPI; must match the CI matrix |
| `dependencies` | `httpx>=0.28` | What the code needs **at runtime** |

Runtime dependencies use **lower bounds (`>=`)**, not exact pins. A library with exact pins conflicts with every other project that installs it. Exact versions belong in the lockfile.

> `httpx` is declared but the code doesn't import it yet. Remove it with `uv remove httpx` if you won't use it: every dependency is attack surface and update noise.

### `[dependency-groups]`

```toml
[dependency-groups]
dev = ["ruff==0.17.8", "mypy==2.5.0", "pytest>=9", "pytest-cov>=7", "pre-commit>=4"]
```

Dependency groups (PEP 735) hold tools that are needed to **develop** the project but are never published with it. `uv sync` installs the `dev` group by default.

The tools that decide whether CI passes (`ruff`, `mypy`) use **exact pins (`==`)**. A new Ruff release can add rules or change formatting; with an exact pin, that change arrives as a Dependabot pull request you review, not as a surprise CI failure.

> **Groups vs. extras.** `[project.optional-dependencies]` ("extras", installed with `pip install ".[dev]"`) are published with the package and meant for end users, such as `httpx[http2]`. Development tools belong in `[dependency-groups]`. That is why the old CI command `pip install -e ".[dev]"` no longer matched this file.

### `[tool.ruff]`: linter and formatter

Ruff replaces flake8, isort, pyupgrade, bandit, Black and dozens of plugins with one fast tool. It has two commands:

- `ruff check`: the **linter** finds bugs and bad patterns. Some can be fixed automatically with `--fix`.
- `ruff format`: the **formatter** rewrites the code layout (spaces, quotes, line breaks). It is compatible with Black.

General settings:

| Setting | Meaning |
| --- | --- |
| `line-length = 88` | Maximum line length the formatter aims for (Black's default) |
| `src = ["src", "tests"]` | Where first-party code lives, so imports are sorted into the right block |
| `target-version` (not set) | Inferred from `requires-python`; setting it twice risks a mismatch |

#### Selected rule sets

Ruff only enables `E` and `F` by default. A production project enables more families. Each code is a prefix that turns on a whole family:

| Code | Source | What it catches | Example |
| --- | --- | --- | --- |
| `E`, `W` | pycodestyle | PEP 8 style | Wrong spacing, invalid escape sequences |
| `F` | Pyflakes | Real errors | Unused imports, undefined names |
| `I` | isort | Import order | stdlib → third-party → first-party blocks |
| `N` | pep8-naming | Naming | `class my_class`, `def MyFunction` |
| `B` | flake8-bugbear | Likely bugs | `def f(x=[])` (mutable default) |
| `UP` | pyupgrade | Outdated syntax | `Optional[int]` → `int \| None` |
| `S` | bandit | Security | `eval()`, `subprocess(shell=True)`, hardcoded passwords, `requests` without timeout |
| `SIM` | flake8-simplify | Code that can be simpler | Nested `if` that could be one condition |
| `C4` | flake8-comprehensions | Unneeded calls | `list([x for x in y])` |
| `PT` | flake8-pytest-style | pytest conventions | Wrong `parametrize` argument format |
| `PTH` | flake8-use-pathlib | `os.path` usage | `os.path.join` → `Path / "x"` |
| `PL` | Pylint | Complexity and dubious code | Too many arguments or branches, magic numbers |
| `PERF` | Perflint | Slow loop patterns | Appending in a loop instead of a comprehension |
| `T20` | flake8-print | Debug leftovers | `print()` in library code (use `logging`) |
| `ERA` | eradicate | Commented-out code | `# x = compute()` |
| `TID` | flake8-tidy-imports | Import policy | With `ban-relative-imports = "all"`, `from .x import y` is rejected |
| `RUF` | Ruff | Ruff's own rules | Ambiguous Unicode characters, unused `noqa` comments |

Look up any rule with `uv run ruff rule S101`.

#### Exceptions

```toml
ignore = ["E501"]
```

`E501` (line too long) is off because the formatter already handles line length. Having both would report lines the formatter chose not to split, such as long strings.

```toml
[tool.ruff.lint.per-file-ignores]
"__init__.py" = ["F401"]
"tests/**" = ["S101", "PLR2004"]
```

- In `__init__.py`, imports often exist to re-export names, so "unused import" is a false positive.
- In tests, `assert` is how pytest works (`S101` warns about it only because `python -O` strips asserts from production code), and literal numbers like `5` are expected values, not magic numbers (`PLR2004`).

Ignore rules by file or by line (`# noqa: S603`), never globally, unless the whole rule makes no sense for the project.

#### Formatter

| Setting | Meaning |
| --- | --- |
| `quote-style = "double"` | Use `"text"`, not `'text'` |
| `docstring-code-format = true` | Also format code examples inside docstrings |
| `line-ending = "lf"` | Write Unix line endings, even on Windows, so files don't change depending on who saved them |

### `[tool.mypy]`: type checking

Ruff checks style and patterns; **mypy checks that types are consistent.** It catches calls such as `sumar("2", 3)` before the code runs.

| Setting | Meaning |
| --- | --- |
| `strict = true` | Every function needs type annotations, and implicit `Any` is an error. Easy to adopt at the start, very hard to add later |
| `files = ["src", "tests"]` | What `uv run mypy` checks with no arguments |
| `warn_unreachable = true` | Reports code that can never run, which usually hides a logic error |

The empty file `src/labs_claude_ci_practice/py.typed` (PEP 561) tells mypy in *other* projects that this package ships type information.

### `[tool.pytest.ini_options]`: tests

| Option | Meaning |
| --- | --- |
| `testpaths = ["tests"]` | Only look for tests in `tests/` |
| `-ra` | Print a short summary of every skipped or failed test |
| `--strict-markers` | A misspelled marker (`@pytest.mark.slwo`) is an error, not a silent no-op |
| `--strict-config` | An invalid option in this section is an error |
| `--import-mode=importlib` | Import test files without changing `sys.path`; recommended for new projects |
| `--cov`, `--cov-report=term-missing` | Measure coverage on every run and list uncovered lines |
| `xfail_strict = true` | A test marked "expected to fail" that passes becomes a failure, so stale markers get removed |
| `filterwarnings = ["error"]` | Any warning, such as a deprecation, fails the test. You find out before the next major version breaks you |

### `[tool.coverage]`: coverage

| Option | Meaning |
| --- | --- |
| `source` | Measure only this package, not the tests or third-party libraries |
| `branch = true` | Count both sides of every `if`, not just executed lines |
| `fail_under = 90` | The test run fails below 90% coverage |
| `show_missing`, `skip_covered` | Show only files with gaps, and the missing line numbers |
| `exclude_also` | Lines that are never meant to run in tests |

Coverage shows what is **not** tested; a high number doesn't prove the tests are good. 90% is a common production threshold. Raise it gradually rather than chasing 100%.

## 2. `uv.lock`: the lockfile

`pyproject.toml` says "httpx 0.28 or later". `uv.lock` records the result: **httpx 0.29.0 plus every indirect dependency at an exact version, with file hashes.** Thanks to it, your machine, a teammate's machine and CI install exactly the same thing.

- Commit `uv.lock` to Git.
- Never edit it by hand. Use `uv add`, `uv remove`, `uv lock --upgrade-package <name>`.
- `uv sync --locked` (used in CI) fails if `uv.lock` doesn't match `pyproject.toml`, which means someone edited `pyproject.toml` without running `uv lock`.

## 3. `.pre-commit-config.yaml`: hooks before each commit

[pre-commit](https://pre-commit.com) installs a Git hook. Each time you run `git commit`, it runs these checks on the **staged files**. If one fails, the commit is cancelled, and many hooks fix the file for you: review the change, `git add` it and commit again.

New to pre-commit? See the step-by-step [pre-commit guide](pre-commit-guide.md).

| Hook | Source | What it does |
| --- | --- | --- |
| `trailing-whitespace` | pre-commit-hooks | Removes spaces at line ends |
| `end-of-file-fixer` | pre-commit-hooks | Ensures each file ends with one newline |
| `mixed-line-ending --fix=lf` | pre-commit-hooks | Converts CRLF (Windows) to LF |
| `check-yaml`, `check-toml` | pre-commit-hooks | Rejects files that don't parse |
| `check-merge-conflict` | pre-commit-hooks | Rejects leftover `<<<<<<<` markers |
| `check-added-large-files` | pre-commit-hooks | Rejects files over 500 KB (datasets, binaries) |
| `detect-private-key` | pre-commit-hooks | Rejects committed private keys |
| `debug-statements` | pre-commit-hooks | Rejects `breakpoint()` and `pdb` imports |
| `ruff-check --fix` | ruff-pre-commit | Lint and apply safe fixes; `--exit-non-zero-on-fix` stops the commit so you see what changed |
| `ruff-format` | ruff-pre-commit | Format. It runs **after** the linter because fixes can change the layout |
| `uv-lock --check` | uv-pre-commit | Fails if `uv.lock` is out of sync with `pyproject.toml`; fix with `uv lock` |
| `mypy` | local | Runs mypy from the project environment, so it sees the real dependencies |

Key points:

- **`rev` is an exact version.** Each hook repository is pinned to a tag; Dependabot updates it. Keep the `ruff-pre-commit` `rev` equal to the Ruff version in `pyproject.toml`, otherwise your hook and CI can disagree.
- **Most hooks run in their own isolated environment** that pre-commit builds the first time. The `local` mypy hook is the exception: it uses `uv run`, because mypy needs the project's dependencies to check types.
- **pre-commit is a convenience, not a guarantee.** Anyone can skip it with `git commit --no-verify`, or simply not install it. That's why CI repeats the checks.

Useful commands:

```bash
uv run pre-commit install              # enable the hook (once per clone)
uv run pre-commit run --all-files      # run on the whole repository
uv run pre-commit run ruff-check       # run a single hook
uv run pre-commit autoupdate           # update revs by hand (Dependabot does this weekly)
```

### `.gitattributes`

```text
* text=auto eol=lf
```

Git stores text files with LF line endings and checks them out with LF, even on Windows. Without it, Windows editors can turn every line into a diff. It works together with Ruff's `line-ending = "lf"` and the `mixed-line-ending` hook.

## 4. `.github/workflows/ci.yml`: continuous integration

```yaml
env:
  UV_FROZEN: "1"
```

`UV_FROZEN` makes `uv run` use `uv.lock` as it is and never re-resolve versions in CI.

| Step | What it does |
| --- | --- |
| `matrix.python-version: ["3.14"]` | Runs the job once per supported Python: the minimum from `requires-python` and every newer stable release (add 3.15 once it is final) |
| `fail-fast: false` | If one Python version fails, the others still finish, so you see every result |
| `actions/checkout@<sha> # v7.0.1` | Downloads the code; `persist-credentials: false` doesn't leave the token on disk |
| `astral-sh/setup-uv@<sha> # v10.4.2` | Installs uv and the requested Python, and caches downloaded packages |
| `uv sync --locked` | Installs from `uv.lock`; fails if the lockfile is stale |
| `ruff check --output-format=github` | Lint; errors appear as annotations on the pull request lines |
| `ruff format --check` | Fails if any file isn't formatted; it doesn't modify anything |
| `mypy` | Type check |
| `pytest` | Tests, plus the coverage threshold |

**Actions are pinned by commit SHA, not by tag.** A tag like `v7` can be moved to different code, so a compromised action could run in your pipeline. A SHA can't change. The `# v7.0.1` comment keeps it readable, and Dependabot updates both the SHA and the comment.

> On GitHub, add a branch protection rule (or ruleset) for `main` that requires the CI checks to pass before merging. Without it, CI only reports; it doesn't block.

## 5. `.github/dependabot.yml`: automatic updates

Dependabot is a GitHub bot. It reads this file, checks for new versions on a schedule and opens a pull request for each update. CI runs on that pull request, so you merge only what passes.

New to Dependabot? See the step-by-step [Dependabot guide](dependabot-guide.md).

It watches three ecosystems:

| `package-ecosystem` | Updates | PR prefix |
| --- | --- | --- |
| `uv` | `pyproject.toml` and `uv.lock` | `deps` |
| `github-actions` | SHAs in `.github/workflows/*.yml` | `ci` |
| `pre-commit` | `rev` values in `.pre-commit-config.yaml` | `chore` |

Settings:

| Setting | Meaning |
| --- | --- |
| `schedule: weekly, monday` | One batch a week instead of a constant trickle |
| `cooldown.default-days: 7` | Ignore versions younger than 7 days. Most malicious or broken releases are found and pulled within days, so this is cheap supply-chain protection |
| `semver-major-days: 14` | Major versions (which may break things) wait two weeks |
| `groups` | Bundles all minor and patch updates into **one** pull request per ecosystem. Major updates still come one per pull request, so you can review each one |
| `open-pull-requests-limit: 5` | Caps how many pull requests can be open at once |
| `labels`, `commit-message.prefix` | Make Dependabot pull requests easy to filter |

> Labels must exist in the repository; create them with `gh label create dependencies` (and `python`, `github-actions`, `pre-commit`), or Dependabot will report a warning. Security updates are separate: enable **Dependabot alerts** and **security updates** in *Settings → Code security*.

When Ruff is updated, Dependabot opens one pull request for `pyproject.toml`/`uv.lock` and another for `.pre-commit-config.yaml`. Merge both so the versions stay equal.

## 6. uv or pip: what changes

The project uses **uv**. Both tools install packages from PyPI and read `pyproject.toml`; the difference is everything around that.

| | uv | pip |
| --- | --- | --- |
| Speed | 10–100× faster (Rust, global cache) | Slower |
| Virtual environment | Created and used automatically (`.venv`) | You run `python -m venv .venv` and activate it |
| Python versions | Installs Python itself, reads `.python-version` | Uses whichever Python is installed |
| Lockfile | `uv.lock`, cross-platform, with hashes | None built in. Needs `pip-tools` (`requirements.txt` with hashes) or the experimental `pip lock` |
| Dependency groups | Native (`uv sync`, `uv add --group dev`) | Supported since pip 25.1: `pip install --group dev` |
| Add a dependency | `uv add httpx` edits `pyproject.toml` and the lockfile | Edit `pyproject.toml` by hand, then reinstall |
| Dependabot ecosystem | `uv` | `pip` |
| Availability | Must be installed | Comes with Python |

**Recommendation:** use uv. With pip and no lockfile, `>=` ranges resolve to whatever is newest on the day you install, so CI can break with no change in your code.

### Switching this project to pip

If you choose pip, change these files:

**1. `pyproject.toml`:** no change. `[dependency-groups]` works with pip 25.1 or later.

**2. Local setup:**

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (PowerShell: .venv\Scripts\Activate.ps1)
source .venv/bin/activate         # Linux/macOS
python -m pip install --upgrade pip
pip install -e . --group dev
pre-commit install
```

Then run tools directly (`pytest`, `ruff check .`) instead of through `uv run`.

**3. `.pre-commit-config.yaml`:** remove the `uv-pre-commit` block, and change the mypy entry to `entry: mypy`.

**4. `.github/workflows/ci.yml`:** replace the uv steps:

```yaml
- uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
  with:
    python-version: ${{ matrix.python-version }}
    cache: pip
    cache-dependency-path: pyproject.toml
- run: python -m pip install --upgrade pip
- run: pip install -e . --group dev
- run: ruff check --output-format=github .
- run: ruff format --check .
- run: mypy
- run: pytest
```

Also remove the `UV_FROZEN` variable.

**5. `.github/dependabot.yml`:** change `package-ecosystem: "uv"` to `package-ecosystem: "pip"`.

**6. Delete `uv.lock`.** To keep reproducible installs with pip, add [pip-tools](https://pip-tools.readthedocs.io) and commit the `requirements*.txt` files it generates with `pip-compile --generate-hashes`. That is the work uv does for you.

## Checklist for a new clone

1. Install uv: `winget install astral-sh.uv` (Windows) or `curl -LsSf https://astral.sh/uv/install.sh | sh`.
2. `uv sync`
3. `uv run pre-commit install`
4. `uv run pre-commit run --all-files`; everything should pass.
5. On GitHub: protect `main` with required CI checks, create the Dependabot labels, enable Dependabot alerts and security updates.
