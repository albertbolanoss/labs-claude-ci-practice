# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Compact failed CI logs for Claude and turn its diagnosis into a PR comment.

Claude only diagnoses. This script does everything around it as plain code
with tests (tests/test_doctor.py): it shrinks the logs before Claude reads
them, writes the pull request comment, and decides whether the failed jobs
are re-run.

Usage (uv runs it as a script, without installing the project):

    uv run ci/doctor.py log <raw.log> <failed.log>
    uv run ci/doctor.py comment <diagnosis.json> <comment.md>

``log`` removes what ``gh run view --log-failed`` repeats on every line (job,
step and timestamp), color codes and ``##[endgroup]`` markers, and keeps the
last MAX_LOG_CHARS characters.

``comment`` reads these environment variables, all set by the workflow:

    RUN_ATTEMPT          attempt number of the failed CI run (default 1)
    RUN_URL              link to the failed CI run (optional)
    HEAD_SHA             commit the CI run tested (optional)
    GITHUB_OUTPUT        receives ``rerun=true`` or ``rerun=false``
    GITHUB_STEP_SUMMARY  receives a copy of the comment

Exit codes: 0 done, 1 unreadable logs or invalid diagnosis, 2 bad usage.
Guide: docs/claude-ci-doctor-guide.md
"""

import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

TITLE = "Claude CI doctor"
MARKER = "<!-- claude-ci-doctor -->"  # first line of the comment; finds it again
CATEGORIES = (
    "lockfile",
    "lint",
    "format",
    "types",
    "tests",
    "coverage",
    "infrastructure",
    "unknown",
)
FIXABLE_BY_CLAUDE = frozenset({"lint", "format", "types", "tests", "coverage"})
RERUN_CATEGORY = "infrastructure"
MIN_CONFIDENCE = 0.8
MAX_LOG_CHARS = 100_000
MAX_TEXT_CHARS = 800
MAX_COMMANDS = 3
# Commands the comment may suggest: their first words. Shell syntax is refused.
SAFE_COMMANDS = (
    ("uv", "lock"),
    ("uv", "sync"),
    ("uv", "run", "ruff"),
    ("uv", "run", "mypy"),
    ("uv", "run", "pytest"),
    ("uv", "run", "pre-commit", "run"),
)
SHELL_SYNTAX = frozenset(";&|$`<>\\")
MARKDOWN_SPECIAL = "\\`*_[]<>|!~#"
OMITTED = "[earlier log lines omitted]"
# "<job>\t<step>\t", then an optional byte order mark and timestamp.
LOG_PREFIX = re.compile(r"([^\t]*)\t([^\t]*)\t\ufeff?(?:\d{4}-\d{2}-\d{2}T[\d:.]+Z ?)?")
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SHA = re.compile(r"[0-9a-f]{7,40}")
USAGE = (
    "usage: uv run ci/doctor.py log <raw.log> <failed.log>\n"
    "       uv run ci/doctor.py comment <diagnosis.json> <comment.md>\n"
)


@dataclass(frozen=True, slots=True)
class Diagnosis:
    """Claude's answer: why CI failed and how to fix it."""

    failed_step: str
    category: str
    summary: str
    cause: str
    fix: str
    commands: tuple[str, ...]
    confidence: float


def compact_log(raw: str, limit: int = MAX_LOG_CHARS) -> str:
    """Return the failed-step logs without per-line prefixes, in ``limit`` chars."""
    lines: list[str] = []
    section: tuple[str, str] | None = None
    for raw_line in raw.splitlines():
        text = ANSI_ESCAPE.sub("", raw_line)
        match = LOG_PREFIX.match(text)
        if match:
            job, step = match.group(1), match.group(2)
            if (job, step) != section:
                section = (job, step)
                lines.append(f"=== {job} / {step}")
            text = text[match.end() :]
        if text.strip() != "##[endgroup]":
            lines.append(text.rstrip())
    compact = "\n".join(lines).strip()
    if len(compact) > limit:
        tail = compact[-limit:]
        compact = f"{OMITTED}\n{tail[tail.find('\n') + 1 :]}"
    return f"{compact}\n" if compact else ""


def _text(item: dict[str, object], name: str) -> str:
    """Return the non-empty string ``item[name]`` or raise ``ValueError``."""
    value = item.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name!r} must be a non-empty string")
    return value


def parse_diagnosis(data: object) -> Diagnosis:
    """Validate Claude's JSON answer and return it as a ``Diagnosis``."""
    if not isinstance(data, dict):
        raise ValueError("the diagnosis must be a JSON object")
    category = _text(data, "category")
    if category not in CATEGORIES:
        raise ValueError(f"'category' must be one of {', '.join(CATEGORIES)}")
    confidence = data.get("confidence")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, int | float)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("'confidence' must be a number from 0 to 1")
    commands = data.get("commands")
    if not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
        raise ValueError("'commands' must be a list of strings")
    return Diagnosis(
        failed_step=_text(data, "failed_step"),
        category=category,
        summary=_text(data, "summary"),
        cause=_text(data, "cause"),
        fix=_text(data, "fix"),
        commands=tuple(commands),
        confidence=float(confidence),
    )


def should_rerun(diagnosis: Diagnosis, attempt: int) -> bool:
    """Return whether to re-run the failed jobs: sure infrastructure, first attempt."""
    return (
        diagnosis.category == RERUN_CATEGORY
        and diagnosis.confidence >= MIN_CONFIDENCE
        and attempt == 1
    )


def _is_safe(command: str) -> bool:
    """Return whether ``command`` is a known uv command without shell syntax."""
    words = tuple(command.split())
    return not SHELL_SYNTAX.intersection(command) and any(
        words[: len(prefix)] == prefix for prefix in SAFE_COMMANDS
    )


def safe_commands(commands: Sequence[str]) -> tuple[str, ...]:
    """Return the first ``MAX_COMMANDS`` commands that are known uv commands."""
    normalized = (" ".join(command.split()) for command in commands)
    return tuple(command for command in normalized if _is_safe(command))[:MAX_COMMANDS]


def escape_markdown(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Return ``text`` on one line, cut to ``limit``, with Markdown and @ disarmed."""
    one_line = " ".join(text.split())
    if len(one_line) > limit:
        one_line = one_line[: limit - 3].rstrip() + "..."
    escaped = "".join(
        f"\\{char}" if char in MARKDOWN_SPECIAL else char for char in one_line
    )
    return escaped.replace("@", "@\u200b")  # a zero-width space stops mentions


def next_step(diagnosis: Diagnosis, attempt: int) -> str:
    """Return the comment's last line: what happens or what to do next."""
    if should_rerun(diagnosis, attempt):
        return (
            "**Re-run:** the failure does not come from the code, "
            "so the failed jobs were re-run once."
        )
    if diagnosis.category == RERUN_CATEGORY:
        reason = (
            f"this was already attempt {attempt}"
            if attempt > 1
            else f"the confidence is below {MIN_CONFIDENCE}"
        )
        return (
            f"**Not re-run:** {reason}. "
            "Re-run the failed jobs yourself if the failure looks transient."
        )
    if diagnosis.category in FIXABLE_BY_CLAUDE:
        return (
            "**Next:** fix it, or comment "
            "`@claude fix the CI failure described above` on this pull request."
        )
    if diagnosis.category == "lockfile":
        return (
            "**Next:** run `uv lock` and commit `uv.lock`. Claude cannot do it "
            "in CI: claude.yml only lets it run `uv run` checks."
        )
    return "**Next:** open the failed run for the full logs."


def render_comment(
    diagnosis: Diagnosis, *, attempt: int, run_url: str = "", head_sha: str = ""
) -> str:
    """Return the Markdown comment for ``diagnosis``, starting with the marker."""
    lines = [
        MARKER,
        f"## {TITLE}",
        "",
        f"**CI failed at** {escape_markdown(diagnosis.failed_step)}. "
        f"Category: `{diagnosis.category}`, confidence {diagnosis.confidence:.2f}.",
        "",
        escape_markdown(diagnosis.summary),
        "",
        f"**Cause:** {escape_markdown(diagnosis.cause)}",
        "",
        f"**Fix:** {escape_markdown(diagnosis.fix)}",
    ]
    commands = safe_commands(diagnosis.commands)
    if commands:
        lines += ["", "Check it locally:", "", "```bash", *commands, "```"]
    footer = [f"attempt {attempt}"]
    if SHA.fullmatch(head_sha):
        footer.insert(0, f"commit `{head_sha[:7]}`")
    if run_url.startswith("https://") and not set(run_url) & set(" ()<>"):
        footer.insert(0, f"[failed run]({run_url})")
    lines += ["", next_step(diagnosis, attempt), "", f"<sub>{', '.join(footer)}</sub>"]
    return "\n".join(lines) + "\n"


def command(level: str, message: str) -> str:
    """Return a workflow command line, such as ``::error title=...::message``."""
    escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{level} title={TITLE}::{escaped}\n"


def _append(path: str | None, text: str) -> None:
    """Append ``text`` to the file at ``path``, if there is one."""
    if path:
        with Path(path).open("a", encoding="utf-8") as file:
            file.write(text)


def _log(source: Path, target: Path) -> int:
    """Write the compacted form of the logs in ``source`` to ``target``."""
    try:
        raw = source.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        sys.stdout.write(command("error", f"Cannot read the CI logs: {error}"))
        return 1
    target.write_text(compact_log(raw), encoding="utf-8")
    return 0


def _comment(source: Path, target: Path) -> int:
    """Write the comment for the diagnosis in ``source`` and the re-run decision."""
    try:
        attempt = int(os.environ.get("RUN_ATTEMPT") or "1")
    except ValueError:
        attempt = 0
    if attempt < 1:
        sys.stdout.write(command("error", "RUN_ATTEMPT must be a whole number >= 1."))
        return 2
    try:
        diagnosis = parse_diagnosis(json.loads(source.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:  # JSONDecodeError is a ValueError
        sys.stdout.write(command("error", f"Invalid diagnosis from Claude: {error}"))
        return 1

    rerun = should_rerun(diagnosis, attempt)
    comment = render_comment(
        diagnosis,
        attempt=attempt,
        run_url=os.environ.get("RUN_URL", ""),
        head_sha=os.environ.get("HEAD_SHA", ""),
    )
    target.write_text(comment, encoding="utf-8")
    _append(os.environ.get("GITHUB_STEP_SUMMARY"), comment)
    _append(os.environ.get("GITHUB_OUTPUT"), f"rerun={str(rerun).lower()}\n")
    sys.stdout.write(
        command(
            "notice",
            f"{diagnosis.category}, confidence {diagnosis.confidence:.2f}, "
            f"re-run: {'yes' if rerun else 'no'}.",
        )
    )
    return 0


def main(argv: Sequence[str]) -> int:
    """Run the ``log`` or ``comment`` command named in ``argv``; return the exit code."""
    match list(argv):
        case ["log", source, target]:
            return _log(Path(source), Path(target))
        case ["comment", source, target]:
            return _comment(Path(source), Path(target))
        case _:
            sys.stderr.write(USAGE)
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
