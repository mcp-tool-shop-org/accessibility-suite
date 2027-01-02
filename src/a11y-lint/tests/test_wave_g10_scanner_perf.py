"""Wave G10 regression tests for precompiled regexes in a11y_lint.scan_cli_text."""

from __future__ import annotations

import pytest

from a11y_lint.errors import ErrorCodes, Level
from a11y_lint.scan_cli_text import (
    _JARGON_EXPLANATIONS,
    Scanner,
    check_all_caps,
    check_ambiguous_pronouns,
    check_color_only,
    check_error_structure,
    check_jargon,
    check_missing_punctuation,
)


@pytest.mark.parametrize("term", sorted(_JARGON_EXPLANATIONS))
def test_precompiled_jargon_regex_matches_all_terms(term: str) -> None:
    msg = check_jargon(f"Encountered {term} during execution.", "cli.log", 1)
    assert msg is not None
    assert msg.code == ErrorCodes.JARGON_DETECTED
    assert term in msg.what
    assert _JARGON_EXPLANATIONS[term] in msg.fix


@pytest.mark.parametrize(
    "line",
    [
        "Items shown in red require action.",
        "Values highlighted in YELLOW are stale.",
        "Rows marked blue are archived.",
        "Green indicates completion.",
    ],
)
def test_precompiled_color_only_regex_variants(line: str) -> None:
    msg = check_color_only(line, None, 1)
    assert msg is not None
    assert msg.level == Level.ERROR
    assert msg.code == ErrorCodes.COLOR_ONLY_INFO


def test_precompiled_all_caps_punctuation_structure_and_pronouns() -> None:
    assert check_all_caps("HTTP HTTPS ERROR WARN DEBUG FATAL TRACE ok", None, 1) is None
    caps = check_all_caps("CRITICAL FAILURE OCCURRED", None, 1)
    assert caps is not None and caps.code == ErrorCodes.ALL_CAPS_MESSAGE

    punct = check_missing_punctuation("invalid configuration provided", None, 1)
    assert punct is not None and punct.code == ErrorCodes.NO_PUNCTUATION
    assert check_missing_punctuation("invalid configuration provided!", None, 1) is None

    struct = check_error_structure("Exception encountered while parsing.", None, 1)
    assert struct is not None and struct.code == ErrorCodes.MISSING_WHY
    assert (
        check_error_structure("Exception encountered because input is empty.", None, 1)
        is None
    )

    pronoun = check_ambiguous_pronouns("  These were rejected.", None, 1)
    assert pronoun is not None and pronoun.code == ErrorCodes.AMBIGUOUS_PRONOUN
    assert "'these'" in pronoun.what


def test_scanner_large_log_single_pass_accuracy() -> None:
    lines = ["Operation completed cleanly."] * 1998
    lines.append("ERROR: Unexpected EOF shown in red")
    lines.append("It failed because of OOM.")
    scanner = Scanner()
    messages = scanner.scan_text("\n".join(lines), file="bulk.log")
    codes = {m.code for m in messages}
    assert ErrorCodes.JARGON_DETECTED in codes
    assert ErrorCodes.COLOR_ONLY_INFO in codes
    assert ErrorCodes.NO_PUNCTUATION in codes
    assert ErrorCodes.MISSING_WHY in codes
    assert ErrorCodes.AMBIGUOUS_PRONOUN in codes
    assert scanner.error_count == 1
