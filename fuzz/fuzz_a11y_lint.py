#!/usr/bin/env python3
"""PythonAtheris harness for ``a11y_lint`` CLI scanning, validation, and reporting."""

from __future__ import annotations

import json
import math
import sys

try:
    import atheris
except ImportError:  # pragma: no cover - exercised on Windows / macOS
    atheris = None  # type: ignore[assignment]

from fuzz_common import FallbackFuzzedDataProvider, instrument

with instrument(__name__ == "__main__"):
    from a11y_lint.errors import A11yMessage, Level
    from a11y_lint.report_md import MarkdownReporter, generate_badge_md
    from a11y_lint.render import render, render_batch
    from a11y_lint.scan_cli_text import Scanner, get_rule_names
    from a11y_lint.scorecard import create_scorecard
    from a11y_lint.validate import MessageValidator, is_valid, validate_and_convert, validate_dict


def _make_fdp(data: bytes):
    if atheris is not None:
        return atheris.FuzzedDataProvider(data)
    return FallbackFuzzedDataProvider(data)


def check_a11y_lint(data: bytes) -> None:
    """Property checks for a11y_lint scanner, validator, scorecard, and renderers."""
    fdp = _make_fdp(data)
    mode = fdp.ConsumeIntInRange(0, 2)

    if mode == 0:
        # Scanner + scorecard + markdown/plain rendering on arbitrary CLI text
        text = fdp.ConsumeUnicodeNoSurrogates(512)
        scanner = Scanner()
        messages = scanner.scan_text(text, file="<fuzz>")
        assert messages == Scanner().scan_text(text, file="<fuzz>"), "Scanner non-deterministic"
        for msg in messages:
            assert validate_dict(msg.to_dict()) == []
            assert is_valid(msg)

        card = create_scorecard(messages, name="Fuzz Assessment")
        assert 0.0 <= card.overall_score <= 100.0 and math.isfinite(card.overall_score)
        _ = card.summary()
        _ = card.to_dict()
        _ = render_batch(messages, color=fdp.ConsumeBool())
        _ = MarkdownReporter(include_timestamp=False).render(messages)
        _ = MarkdownReporter(include_timestamp=False).render_scorecard(card)
        _ = generate_badge_md(card.overall_score)
        return

    if mode == 1:
        # Schema validation + from_dict on arbitrary JSON payloads
        raw = fdp.ConsumeUnicodeNoSurrogates(512)
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            return
        if isinstance(obj, dict):
            errs = validate_dict(obj)
            res = validate_and_convert(obj)
            if not errs:
                assert isinstance(res, A11yMessage)
                assert is_valid(res)
            mv = MessageValidator()
            mv.validate(obj)
            _ = mv.summary()
            _ = mv.error_report()

        # Also test direct A11yMessage.from_dict resilience when given malformed dicts
        if isinstance(obj, dict):
            try:
                A11yMessage.from_dict(obj)
            except (KeyError, TypeError, ValueError) as exc:
                # Documented rejection errors on malformed dicts are expected; unexpected exceptions still fail.
                _ = exc
        return

    # Mode 2: Rule enable/disable + single-line scanning + render
    rule_names = get_rule_names()
    scanner = Scanner()
    for name in rule_names:
        if fdp.ConsumeBool():
            scanner.disable_rule(name)
    for name in rule_names:
        if fdp.ConsumeBool():
            scanner.enable_rule(name)
    line = fdp.ConsumeUnicodeNoSurrogates(256)
    msgs = scanner.scan_line(line, file="fuzz.txt", line_num=fdp.ConsumeIntInRange(1, 1000))
    for msg in msgs:
        assert msg.level in (Level.OK, Level.WARN, Level.ERROR)
        _ = render(msg, color=fdp.ConsumeBool())


def TestOneInput(data: bytes) -> None:
    check_a11y_lint(data)


def main() -> int:
    if atheris is None:
        print("atheris is not installed; run pytest tests/test_fuzz_corpus.py instead.", file=sys.stderr)
        return 2
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":
    sys.exit(main())
