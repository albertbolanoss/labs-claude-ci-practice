import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest


def _load_verdict() -> ModuleType:
    """Import ci/verdict.py, a uv script that is not part of the package."""
    path = Path(__file__).resolve().parents[1] / "ci" / "verdict.py"
    spec = importlib.util.spec_from_file_location("verdict", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


verdict = _load_verdict()


def _finding(**overrides: object) -> dict[str, object]:
    """Return one valid finding, as Claude answers it, with ``overrides`` applied."""
    finding: dict[str, object] = {
        "file": "src/labs_claude_ci_practice/calculadora.py",
        "line": 12,
        "severity": "high",
        "confidence": 0.9,
        "category": "security",
        "title": "eval on caller input",
        "explanation": "The expression comes from the caller. Parse it instead.",
    }
    finding.update(overrides)
    return finding


def _answer(*findings: object) -> dict[str, object]:
    """Return a whole answer from Claude with the given findings."""
    return {"summary": "Adds an expression parser.", "findings": list(findings)}


def test_parse_report_accepts_a_valid_answer() -> None:
    report = verdict.parse_report(_answer(_finding(), _finding(line=0, confidence=1)))
    assert report.summary == "Adds an expression parser."
    assert [finding.line for finding in report.findings] == [12, 0]
    assert report.findings[1].confidence == 1.0


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "must be a JSON object"),
        ({"findings": []}, "'summary' must be a string"),
        ({"summary": "x"}, "'findings' must be a list"),
        ({"summary": "x", "findings": "none"}, "'findings' must be a list"),
        (_answer("not an object"), "each finding must be a JSON object"),
        (_answer(_finding(line=-1)), "'line' must be an integer"),
        (_answer(_finding(line="12")), "'line' must be an integer"),
        (_answer(_finding(line=True)), "'line' must be an integer"),
        (_answer(_finding(confidence=1.5)), "'confidence' must be a number"),
        (_answer(_finding(confidence=True)), "'confidence' must be a number"),
        (_answer(_finding(confidence=float("nan"))), "'confidence' must be a number"),
        (_answer(_finding(severity="critical")), "'severity' must be one of"),
        (_answer(_finding(file="")), "'file' must be a non-empty string"),
        (_answer(_finding(title=None)), "'title' must be a non-empty string"),
    ],
)
def test_parse_report_rejects_an_invalid_answer(data: object, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        verdict.parse_report(data)


@pytest.mark.parametrize(
    ("severity", "confidence", "expected"),
    [
        ("high", 0.8, True),
        ("high", 1.0, True),
        ("high", 0.79, False),
        ("medium", 1.0, False),
        ("low", 0.95, False),
    ],
)
def test_is_blocking(severity: str, confidence: float, expected: bool) -> None:
    report = verdict.parse_report(
        _answer(_finding(severity=severity, confidence=confidence))
    )
    assert verdict.is_blocking(report.findings[0]) is expected


@pytest.mark.parametrize(
    ("text", "data", "prop"),
    [
        ("plain", "plain", "plain"),
        ("50%", "50%25", "50%25"),
        ("a\r\nb", "a%0D%0Ab", "a%0D%0Ab"),
        ("a: b, c", "a: b, c", "a%3A b%2C c"),
        ("::error::x", "::error::x", "%3A%3Aerror%3A%3Ax"),
    ],
)
def test_escape_workflow_command(text: str, data: str, prop: str) -> None:
    assert verdict.escape_data(text) == data
    assert verdict.escape_property(text) == prop


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        (
            {},
            "::error file=src/labs_claude_ci_practice/calculadora.py,line=12,"
            "title=Claude gate%3A high security (0.90)::eval on caller input: "
            "The expression comes from the caller. Parse it instead.\n",
        ),
        (
            {"severity": "medium", "line": 0, "explanation": "Two\nlines."},
            "::warning file=src/labs_claude_ci_practice/calculadora.py,"
            "title=Claude gate%3A medium security (0.90)::eval on caller input: "
            "Two%0Alines.\n",
        ),
        (
            {"severity": "low", "confidence": 0.5, "file": "a,b.py"},
            "::notice file=a%2Cb.py,line=12,"
            "title=Claude gate%3A low security (0.50)::eval on caller input: "
            "The expression comes from the caller. Parse it instead.\n",
        ),
    ],
)
def test_annotation(overrides: dict[str, object], expected: str) -> None:
    report = verdict.parse_report(_answer(_finding(**overrides)))
    assert verdict.annotation(report.findings[0]) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("two\n  lines", "two lines"),
        ("a | b", "a \\| b"),
        ("<img src=x>", "\\<img src=x\\>"),
        ("![x](http://e)", "\\!\\[x\\](http://e)"),
    ],
)
def test_escape_markdown(text: str, expected: str) -> None:
    assert verdict.escape_markdown(text) == expected


type Runner = Callable[[str, str | None], tuple[int, str]]


@pytest.fixture
def run_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runner:
    """Return a function that runs ``main`` on an answer text in a GATE_MODE."""
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    def run(content: str, mode: str | None) -> tuple[int, str]:
        """Run ``main``; return the exit code and the job summary it wrote."""
        gate = tmp_path / "gate.json"
        gate.write_text(content, encoding="utf-8")
        if mode is None:
            monkeypatch.delenv("GATE_MODE", raising=False)
        else:
            monkeypatch.setenv("GATE_MODE", mode)
        code: int = verdict.main([str(gate)])
        text = summary.read_text(encoding="utf-8") if summary.exists() else ""
        return code, text

    return run


@pytest.mark.parametrize(
    ("mode", "answer", "expected_code", "expected_text"),
    [
        ("report", _answer(_finding()), 0, "**Would block.** 1 finding(s)"),
        (None, _answer(_finding()), 0, "**Would block.**"),
        ("", _answer(_finding()), 0, "Mode: `report`"),
        ("block", _answer(_finding()), 1, "**Blocked.** 1 finding(s)"),
        ("BLOCK", _answer(_finding()), 1, "Mode: `block`"),
        ("block", _answer(_finding(confidence=0.5)), 0, "**Pass.**"),
        ("block", _answer(_finding(severity="medium")), 0, "| medium | 0.90 |"),
        ("block", _answer(), 0, "No findings."),
    ],
)
def test_main_applies_the_rule(
    run_gate: Runner,
    mode: str | None,
    answer: object,
    expected_code: int,
    expected_text: str,
) -> None:
    code, summary = run_gate(json.dumps(answer), mode)
    assert code == expected_code
    assert expected_text in summary


def test_main_sorts_and_marks_findings_in_the_summary(run_gate: Runner) -> None:
    answer = _answer(
        _finding(severity="low", title="low one"),
        _finding(title="high one"),
    )
    _, summary = run_gate(json.dumps(answer), "report")
    assert summary.index("high one") < summary.index("low one")
    assert "| high (blocking) | 0.90 |" in summary


def test_main_rejects_an_unknown_mode(
    run_gate: Runner, capsys: pytest.CaptureFixture[str]
) -> None:
    code, summary = run_gate(json.dumps(_answer()), "bloquear")
    assert code == 2
    assert not summary
    assert "GATE_MODE is 'bloquear'" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "expected_output"),
    [
        ("not json", "failing closed"),
        ('{"summary": "x"}', "'findings' must be a list"),
        (json.dumps(_answer(_finding(severity="critical"))), "'severity' must be"),
    ],
)
def test_main_fails_closed_on_an_invalid_answer(
    run_gate: Runner,
    capsys: pytest.CaptureFixture[str],
    content: str,
    expected_output: str,
) -> None:
    code, summary = run_gate(content, "report")
    assert code == 1
    assert not summary
    assert expected_output in capsys.readouterr().out


def test_main_fails_closed_on_a_missing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("GATE_MODE", raising=False)
    assert verdict.main([str(tmp_path / "missing.json")]) == 1
    assert capsys.readouterr().out.startswith("::error title=Claude gate::")


def test_main_rejects_bad_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert verdict.main([]) == 2
    assert "usage:" in capsys.readouterr().err


def test_main_prints_the_summary_without_github_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    gate = tmp_path / "gate.json"
    gate.write_text(json.dumps(_answer()), encoding="utf-8")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.delenv("GATE_MODE", raising=False)
    assert verdict.main([str(gate)]) == 0
    assert "## Claude gate" in capsys.readouterr().out
