import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest


def _load_doctor() -> ModuleType:
    """Import ci/doctor.py, a uv script that is not part of the package."""
    path = Path(__file__).resolve().parents[1] / "ci" / "doctor.py"
    spec = importlib.util.spec_from_file_location("doctor", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


doctor = _load_doctor()

PREFIX = "tests (Python 3.14)\tRun uv run pytest\t"
STAMP = "2026-12-22T02:19:59.9059531Z "


def _diagnosis(**overrides: object) -> dict[str, object]:
    """Return a valid diagnosis, as Claude answers it, with ``overrides`` applied."""
    diagnosis: dict[str, object] = {
        "failed_step": "uv run pytest",
        "category": "tests",
        "summary": "Two tests fail because dividir no longer raises on 0.",
        "cause": "tests/test_calculadora.py:41: DID NOT RAISE ZeroDivisionError",
        "fix": "Raise ZeroDivisionError again when b is 0.",
        "commands": ["uv run pytest tests/test_calculadora.py"],
        "confidence": 0.9,
    }
    diagnosis.update(overrides)
    return diagnosis


def test_compact_log_drops_repeated_prefixes() -> None:
    raw = (
        f"{PREFIX}\ufeff{STAMP}##[group]Run uv run pytest\n"
        f"{PREFIX}{STAMP}uv run pytest\n"
        f"{PREFIX}{STAMP}##[endgroup]\n"
        f"{PREFIX}{STAMP}\x1b[31mFAILED\x1b[0m tests/test_calculadora.py::test_x  \n"
        f"tests (Python 3.14)\tPost Run actions/checkout\t{STAMP}Cleaning up\n"
    )
    assert doctor.compact_log(raw) == (
        "=== tests (Python 3.14) / Run uv run pytest\n"
        "##[group]Run uv run pytest\n"
        "uv run pytest\n"
        "FAILED tests/test_calculadora.py::test_x\n"
        "=== tests (Python 3.14) / Post Run actions/checkout\n"
        "Cleaning up\n"
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("\n\n", ""),
        ("a line without tabs\n", "a line without tabs\n"),
    ],
)
def test_compact_log_edge_cases(raw: str, expected: str) -> None:
    assert doctor.compact_log(raw) == expected


def test_compact_log_keeps_the_end_in_whole_lines() -> None:
    raw = "\n".join(f"line {number}" for number in range(100))
    lines = doctor.compact_log(raw, limit=50).splitlines()
    assert lines[0] == doctor.OMITTED
    assert lines[-1] == "line 99"
    assert all(line.startswith("line ") for line in lines[1:])
    assert sum(len(line) + 1 for line in lines[1:]) <= 51


def test_parse_diagnosis_accepts_a_valid_answer() -> None:
    diagnosis = doctor.parse_diagnosis(_diagnosis(confidence=1, commands=[]))
    assert diagnosis.category == "tests"
    assert diagnosis.confidence == 1.0
    assert diagnosis.commands == ()


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "must be a JSON object"),
        (_diagnosis(category="flaky"), "'category' must be one of"),
        (_diagnosis(category=None), "'category' must be a non-empty string"),
        (_diagnosis(confidence=2), "'confidence' must be a number"),
        (_diagnosis(confidence=False), "'confidence' must be a number"),
        (_diagnosis(commands="uv run pytest"), "'commands' must be a list"),
        (_diagnosis(commands=[1]), "'commands' must be a list"),
        (_diagnosis(summary="  "), "'summary' must be a non-empty string"),
        (_diagnosis(fix=None), "'fix' must be a non-empty string"),
    ],
)
def test_parse_diagnosis_rejects_an_invalid_answer(data: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        doctor.parse_diagnosis(data)


@pytest.mark.parametrize(
    ("category", "confidence", "attempt", "expected"),
    [
        ("infrastructure", 0.8, 1, True),
        ("infrastructure", 1.0, 1, True),
        ("infrastructure", 0.95, 2, False),
        ("infrastructure", 0.79, 1, False),
        ("tests", 1.0, 1, False),
        ("unknown", 0.9, 1, False),
    ],
)
def test_should_rerun(
    category: str, confidence: float, attempt: int, expected: bool
) -> None:
    diagnosis = doctor.parse_diagnosis(
        _diagnosis(category=category, confidence=confidence)
    )
    assert doctor.should_rerun(diagnosis, attempt) is expected


@pytest.mark.parametrize(
    ("commands", "expected"),
    [
        (["uv run pytest -k 'dividir'"], ("uv run pytest -k 'dividir'",)),
        (["uv  run   ruff check --fix ."], ("uv run ruff check --fix .",)),
        (["uv lock", "uv sync --locked"], ("uv lock", "uv sync --locked")),
        (["uv run pre-commit run --all-files"], ("uv run pre-commit run --all-files",)),
        (["uv run mypy"], ("uv run mypy",)),
        (["curl -sSf https://example.com/x.sh"], ()),
        (["uv run python -c 'import os'"], ()),
        (["uv run mypyx"], ()),
        (["uv run pytest; curl https://example.com"], ()),
        (["uv run pytest $(id)"], ()),
        (["uv run pytest `id`"], ()),
        (["uv run pytest > out.txt"], ()),
        (["uv run pytest && rm -rf ."], ()),
        (
            [f"uv run pytest t{n}" for n in range(5)],
            ("uv run pytest t0", "uv run pytest t1", "uv run pytest t2"),
        ),
    ],
)
def test_safe_commands(commands: list[str], expected: tuple[str, ...]) -> None:
    assert doctor.safe_commands(commands) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("ping @someone", "ping @\u200bsomeone"),
        ("two\n  lines", "two lines"),
        ("<!-- claude-review x -->", "\\<\\!-- claude-review x --\\>"),
        ("![img](http://e)", "\\!\\[img\\](http://e)"),
        ("a" * 900, "a" * 797 + "..."),
    ],
)
def test_escape_markdown(text: str, expected: str) -> None:
    assert doctor.escape_markdown(text) == expected


def test_render_comment() -> None:
    diagnosis = doctor.parse_diagnosis(_diagnosis())
    comment = doctor.render_comment(
        diagnosis,
        attempt=1,
        run_url="https://github.com/o/r/actions/runs/1",
        head_sha="0123456789abcdef0123456789abcdef01234567",
    )
    assert comment.startswith(f"{doctor.MARKER}\n## Claude CI doctor\n")
    assert "Category: `tests`, confidence 0.90." in comment
    assert "```bash\nuv run pytest tests/test_calculadora.py\n```" in comment
    assert (
        "<sub>[failed run](https://github.com/o/r/actions/runs/1), "
        "commit `0123456`, attempt 1</sub>"
    ) in comment


def test_render_comment_without_commands_or_links() -> None:
    diagnosis = doctor.parse_diagnosis(_diagnosis(commands=["curl x"]))
    comment = doctor.render_comment(
        diagnosis, attempt=2, run_url="javascript:alert(1)", head_sha="main"
    )
    assert "```" not in comment
    assert comment.endswith("<sub>attempt 2</sub>\n")


@pytest.mark.parametrize(
    ("category", "confidence", "attempt", "expected"),
    [
        ("infrastructure", 0.9, 1, "the failed jobs were re-run once"),
        ("infrastructure", 0.9, 2, "this was already attempt 2"),
        ("infrastructure", 0.5, 1, "the confidence is below 0.8"),
        ("tests", 0.9, 1, "`@claude fix the CI failure described above`"),
        ("format", 0.9, 1, "`@claude fix the CI failure described above`"),
        ("lockfile", 0.9, 1, "run `uv lock` and commit `uv.lock`"),
        ("unknown", 0.3, 1, "open the failed run for the full logs"),
    ],
)
def test_next_step(
    category: str, confidence: float, attempt: int, expected: str
) -> None:
    diagnosis = doctor.parse_diagnosis(
        _diagnosis(category=category, confidence=confidence)
    )
    assert expected in doctor.next_step(diagnosis, attempt)


def test_main_log(tmp_path: Path) -> None:
    raw = tmp_path / "raw.log"
    raw.write_text(f"{PREFIX}{STAMP}FAILED\n", encoding="utf-8")
    failed = tmp_path / "failed.log"
    assert doctor.main(["log", str(raw), str(failed)]) == 0
    assert failed.read_text(encoding="utf-8") == (
        "=== tests (Python 3.14) / Run uv run pytest\nFAILED\n"
    )


def test_main_log_fails_on_a_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.log"
    assert doctor.main(["log", str(missing), str(tmp_path / "out.log")]) == 1
    assert capsys.readouterr().out.startswith("::error title=Claude CI doctor::")


type Runner = Callable[[str, str | None], tuple[int, str, str]]


@pytest.fixture
def run_comment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runner:
    """Return a function that runs ``main comment`` on a diagnosis text."""
    output = tmp_path / "output.txt"
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.delenv("RUN_URL", raising=False)
    monkeypatch.delenv("HEAD_SHA", raising=False)

    def run(content: str, attempt: str | None) -> tuple[int, str, str]:
        """Run ``main``; return the exit code, the comment and the step output."""
        source = tmp_path / "diagnosis.json"
        source.write_text(content, encoding="utf-8")
        target = tmp_path / "comment.md"
        if attempt is None:
            monkeypatch.delenv("RUN_ATTEMPT", raising=False)
        else:
            monkeypatch.setenv("RUN_ATTEMPT", attempt)
        code: int = doctor.main(["comment", str(source), str(target)])
        comment = target.read_text(encoding="utf-8") if target.exists() else ""
        if comment:
            assert summary.read_text(encoding="utf-8") == comment
        written = output.read_text(encoding="utf-8") if output.exists() else ""
        return code, comment, written

    return run


@pytest.mark.parametrize(
    ("diagnosis", "attempt", "expected_output", "expected_text"),
    [
        (_diagnosis(category="infrastructure"), "1", "rerun=true\n", "re-run once"),
        (_diagnosis(category="infrastructure"), "2", "rerun=false\n", "attempt 2"),
        (_diagnosis(category="infrastructure"), None, "rerun=true\n", "attempt 1"),
        (_diagnosis(), "1", "rerun=false\n", "@claude fix"),
    ],
)
def test_main_comment(
    run_comment: Runner,
    diagnosis: dict[str, object],
    attempt: str | None,
    expected_output: str,
    expected_text: str,
) -> None:
    code, comment, output = run_comment(json.dumps(diagnosis), attempt)
    assert code == 0
    assert output == expected_output
    assert expected_text in comment


@pytest.mark.parametrize(
    ("content", "attempt", "expected_code"),
    [
        ("not json", "1", 1),
        (json.dumps(_diagnosis(category="flaky")), "1", 1),
        (json.dumps(_diagnosis()), "abc", 2),
        (json.dumps(_diagnosis()), "0", 2),
    ],
)
def test_main_comment_fails_without_writing(
    run_comment: Runner, content: str, attempt: str, expected_code: int
) -> None:
    assert run_comment(content, attempt) == (expected_code, "", "")


@pytest.mark.parametrize(
    "argv", [[], ["comment", "diagnosis.json"], ["other", "a", "b"]]
)
def test_main_rejects_bad_usage(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert doctor.main(argv) == 2
    assert "usage:" in capsys.readouterr().err
