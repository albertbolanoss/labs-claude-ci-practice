# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Turn the Claude gate's findings into a job summary, annotations and an exit code.

Claude only reports findings; this script applies the rule that decides the
merge, so the rule is plain code with tests (tests/test_verdict.py).

Usage (uv runs it as a script, without installing the project):

    uv run ci/verdict.py <gate.json>

Environment:
    GATE_MODE            ``report`` (default): never fails the job.
                         ``block``: fails the job on a blocking finding.
    GITHUB_STEP_SUMMARY  file the Markdown summary is appended to. GitHub
                         Actions sets it; without it the summary goes to stdout.

Exit codes: 0 pass, 1 blocked or invalid answer, 2 bad usage or GATE_MODE.
Guide: docs/claude-gate-guide.md
"""

import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

MODES = ("report", "block")
SEVERITIES = ("high", "medium", "low")  # most severe first
LEVELS = {"high": "error", "medium": "warning", "low": "notice"}
BLOCKING_SEVERITY = "high"
MIN_CONFIDENCE = 0.8
MARKDOWN_SPECIAL = "\\`*_[]<>|!~#"
TITLE = "Claude gate"


@dataclass(frozen=True, slots=True)
class Finding:
    """One risky change reported by Claude."""

    file: str
    line: int
    severity: str
    confidence: float
    category: str
    title: str
    explanation: str


@dataclass(frozen=True, slots=True)
class Report:
    """Claude's whole answer: a summary and its findings."""

    summary: str
    findings: tuple[Finding, ...]


def _text(item: dict[str, object], name: str) -> str:
    """Return the non-empty string ``item[name]`` or raise ``ValueError``."""
    value = item.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name!r} must be a non-empty string")
    return value


def _parse_finding(item: object) -> Finding:
    """Validate one finding of Claude's answer and return it as a ``Finding``."""
    if not isinstance(item, dict):
        raise ValueError("each finding must be a JSON object")
    line = item.get("line")
    if isinstance(line, bool) or not isinstance(line, int) or line < 0:
        raise ValueError("'line' must be an integer of at least 0")
    confidence = item.get("confidence")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, int | float)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("'confidence' must be a number from 0 to 1")
    severity = _text(item, "severity")
    if severity not in SEVERITIES:
        raise ValueError(f"'severity' must be one of {', '.join(SEVERITIES)}")
    return Finding(
        file=_text(item, "file"),
        line=line,
        severity=severity,
        confidence=float(confidence),
        category=_text(item, "category"),
        title=_text(item, "title"),
        explanation=_text(item, "explanation"),
    )


def parse_report(data: object) -> Report:
    """Validate Claude's JSON answer and return it as a ``Report``."""
    if not isinstance(data, dict):
        raise ValueError("the answer must be a JSON object")
    summary = data.get("summary")
    if not isinstance(summary, str):
        raise ValueError("'summary' must be a string")
    findings = data.get("findings")
    if not isinstance(findings, list):
        raise ValueError("'findings' must be a list")
    return Report(summary=summary, findings=tuple(map(_parse_finding, findings)))


def is_blocking(finding: Finding) -> bool:
    """Return whether ``finding`` is severe and certain enough to block the merge."""
    return (
        finding.severity == BLOCKING_SEVERITY and finding.confidence >= MIN_CONFIDENCE
    )


def escape_data(text: str) -> str:
    """Escape ``text`` for the message of a GitHub Actions workflow command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    """Escape ``text`` for a property (file, line, title) of a workflow command."""
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def command(level: str, message: str, **properties: str) -> str:
    """Return a workflow command line, such as ``::error file=a.py::message``."""
    props = ",".join(
        f"{key}={escape_property(value)}" for key, value in properties.items()
    )
    head = f"::{level} {props}" if props else f"::{level}"
    return f"{head}::{escape_data(message)}\n"


def annotation(finding: Finding) -> str:
    """Return the workflow command that marks ``finding`` on its line of the PR."""
    properties = {"file": finding.file}
    if finding.line > 0:
        properties["line"] = str(finding.line)
    properties["title"] = (
        f"{TITLE}: {finding.severity} {finding.category} ({finding.confidence:.2f})"
    )
    message = f"{finding.title}: {finding.explanation}"
    return command(LEVELS[finding.severity], message, **properties)


def escape_markdown(text: str) -> str:
    """Return ``text`` on one line with its Markdown special characters escaped."""
    one_line = " ".join(text.split())
    return "".join(
        f"\\{char}" if char in MARKDOWN_SPECIAL else char for char in one_line
    )


def render_summary(report: Report, mode: str, blocking: Sequence[Finding]) -> str:
    """Return the Markdown job summary of ``report`` for the given ``mode``."""
    if not blocking:
        verdict = "**Pass.** No finding meets the blocking rule."
    elif mode == "block":
        verdict = f"**Blocked.** {len(blocking)} finding(s) meet the blocking rule."
    else:
        verdict = (
            f"**Would block.** {len(blocking)} finding(s) meet the blocking rule, "
            "but GATE_MODE is `report`, so the job passes."
        )
    lines = [f"## {TITLE}", "", verdict, "", f"> {escape_markdown(report.summary)}", ""]
    if report.findings:
        lines += [
            "| Severity | Confidence | Category | Location | Finding |",
            "| --- | --- | --- | --- | --- |",
        ]
        ordered = sorted(
            report.findings,
            key=lambda f: (SEVERITIES.index(f.severity), -f.confidence),
        )
        for finding in ordered:
            severity = finding.severity + (
                " (blocking)" if is_blocking(finding) else ""
            )
            location = finding.file + (f":{finding.line}" if finding.line > 0 else "")
            lines.append(
                f"| {severity} | {finding.confidence:.2f} | {finding.category} "
                f"| {escape_markdown(location)} "
                f"| **{escape_markdown(finding.title)}** "
                f"{escape_markdown(finding.explanation)} |"
            )
    else:
        lines.append("No findings.")
    lines += [
        "",
        f"Blocking rule: severity `{BLOCKING_SEVERITY}` and confidence of at least "
        f"{MIN_CONFIDENCE}. Mode: `{mode}`.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str]) -> int:
    """Apply the gate's rule to the answer file named in ``argv``; return the exit code."""
    if len(argv) != 1:
        sys.stderr.write("usage: uv run ci/verdict.py <gate.json>\n")
        return 2
    mode = (os.environ.get("GATE_MODE") or "report").strip().lower()
    if mode not in MODES:
        message = f"GATE_MODE is {mode!r}; use 'report' or 'block'."
        sys.stdout.write(command("error", message, title=TITLE))
        return 2
    try:
        report = parse_report(json.loads(Path(argv[0]).read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:  # JSONDecodeError is a ValueError
        message = f"Invalid answer from Claude, failing closed: {error}"
        sys.stdout.write(command("error", message, title=TITLE))
        return 1

    for finding in report.findings:
        sys.stdout.write(annotation(finding))
    blocking = [finding for finding in report.findings if is_blocking(finding)]
    summary = render_summary(report, mode, blocking)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as file:
            file.write(summary)
    else:
        sys.stdout.write(summary)

    if blocking and mode == "block":
        message = f"Blocked: {len(blocking)} high-severity finding(s) with confidence of at least {MIN_CONFIDENCE}."
        sys.stdout.write(command("error", message, title=TITLE))
        return 1
    if blocking:
        message = f"Would block in block mode: {len(blocking)} finding(s). GATE_MODE is 'report'."
        sys.stdout.write(command("warning", message, title=TITLE))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
