"""Wave G10 regression tests for a11y-ci PR comment Markdown/URL escaping."""

from __future__ import annotations

import pytest

from a11y_ci.pr_comment import (
    _escape_md,
    _format_code_span,
    _safe_http_url,
    render_pr_comment,
)


def test_escape_md_neutralizes_markdown_and_newlines() -> None:
    raw = "Bad\r\n## Heading\n> quote [link](https://evil.example) <script>*_`~|"
    escaped = _escape_md(raw)
    assert "\n" not in escaped
    assert "\r" not in escaped
    assert r"\#\#" in escaped
    assert r"\>" in escaped
    assert r"\[link\]" in escaped
    assert r"\<script\>" in escaped
    assert r"\|" in escaped


def test_format_code_span_prevents_backtick_breakout() -> None:
    assert _format_code_span("plain.html") == "`plain.html`"
    assert _format_code_span("a`b") == "``a`b``"
    assert _format_code_span("`leading`") == "`` `leading` ``"
    assert _format_code_span("line1\nline2") == "`line1 line2`"
    assert _format_code_span(" padded ") == "`  padded  `"


@pytest.mark.parametrize(
    "bad_url",
    [
        None,
        123,
        "",
        "   ",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "file:///etc/passwd",
        "https://docs.example.com/path with space",
        "https://docs.example.com/ctrl\x07char",
        "https:///no-netloc",
    ],
)
def test_safe_http_url_rejects_unsafe_schemes_and_malformed_urls(bad_url) -> None:
    assert _safe_http_url(bad_url) is None


def test_safe_http_url_encodes_markdown_delimiters() -> None:
    safe = _safe_http_url("  https://docs.example.com/rule(1)<tag>  ")
    assert safe == "https://docs.example.com/rule%281%29%3Ctag%3E"


def test_render_pr_comment_escapes_untrusted_fields_and_drops_javascript_url() -> None:
    payload = {
        "tool_version": "1.0.0\n# PWNED",
        "commit_sha": "abc`def1234",
        "run_id": "run-`break`",
        "gate": {
            "decision": "fail",
            "fail_on": "serious` | **hack** | `",
            "counts": {"critical": 1},
            "deltas": {"critical": 1},
        },
        "blocking": [
            "not-a-dict",
            {
                "id": "RULE\n## Fake",
                "severity": "critical",
                "message": "Alt missing\n> spoofed\n[click](https://phish.invalid)<img src=x>",
                "location": "src/`evil`.html\n## injected",
                "help_hint": "Use `alt` | <tag>",
                "help_url": "javascript:alert(1)",
            },
            {
                "id": "RULE.SAFE",
                "severity": "serious",
                "message": "Valid guidance URL",
                "location": "ok.html",
                "help_url": "https://docs.example.com/wcag(2.2)",
            },
        ],
        "artifacts": [
            "ignored-non-dict",
            {"kind": "scorecard | evil", "sha256": "dead`beef0011223344"},
        ],
    }

    md = render_pr_comment(payload, platform="github", top=10)
    assert "javascript:" not in md
    assert "\n## Fake" not in md
    assert "\n## injected" not in md
    assert "\n# PWNED" not in md
    assert "\n> spoofed" not in md
    assert r"\[click\]\(https://phish.invalid\)\<img src=x\>" in md
    assert "``src/`evil`.html ## injected``" in md
    assert "[Read Guidance](https://docs.example.com/wcag%282.2%29)" in md
    assert r"| scorecard \| evil | ``dead`beef001...`` |" in md


def test_render_pr_comment_handles_malformed_top_level_types() -> None:
    md = render_pr_comment(
        {
            "gate": "not-a-dict",
            "blocking": "not-a-list",
            "artifacts": "not-a-list",
        }
    )
    assert "Accessibility Gate: FAIL" in md
    assert "| Findings | 0 | - |" in md
