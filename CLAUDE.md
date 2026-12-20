# CLAUDE.md

Small Python practice project used to demo Claude Code in GitHub Actions.
Keep this file short: the GitHub Action loads it on every run.

## Layout

- `src/labs_claude_ci_practice/`: the package (typed, `py.typed`).
- `tests/`: pytest tests, one `test_<module>.py` per module.
- `docs/`: guides for humans. Do not read or edit them unless the task is about docs.

## Commands

Always run tools through uv so they come from the locked `.venv`:

```bash
uv run ruff check --fix .
uv run ruff format .
uv run mypy
uv run pytest
```

## Conventions

- Match the naming and style of the module you edit.
- Every public function has type hints and a one-line docstring.
- Absolute imports only (relative imports are banned by ruff).
- Invalid input raises a specific exception (`ValueError`, `ZeroDivisionError`...),
  never returns `None` or a magic value.
- New behavior needs tests: use `pytest.mark.parametrize` for cases and
  `pytest.raises` for errors. Coverage must stay at or above 90%.
- Do not add runtime dependencies or change `pyproject.toml`, `uv.lock` or
  `.github/` unless the task asks for it.

## Definition of done

All four commands above pass with no changes left to format.
