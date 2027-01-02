"""
PR Comment Formatter for a11y-ci evidence.
Renders MCP payloads into GitHub or ADO Markdown.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

_MD_SPECIAL_RE = re.compile(r"([\\`*_\[\]()<>#|~])")


def _escape_md(value: Any) -> str:
    """Escape untrusted text for safe single-line Markdown interpolation."""
    text = str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return _MD_SPECIAL_RE.sub(r"\\\1", text)


def _format_code_span(value: Any) -> str:
    """Render untrusted text safely inside a Markdown inline code span without breakout."""
    text = str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    runs = re.findall(r"`+", text)
    fence = "`" * (max((len(r) for r in runs), default=0) + 1)
    if text.startswith("`") or text.endswith("`") or (text.startswith(" ") and text.endswith(" ") and text.strip()):
        return f"{fence} {text} {fence}"
    return f"{fence}{text}{fence}"


def _safe_http_url(url: Any) -> Optional[str]:
    """Allow only http/https guidance URLs, escaping delimiters to prevent link breakout."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return None
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return cleaned.replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")


def render_pr_comment(payload: Dict[str, Any], *, platform: str = "github", top: int = 10) -> str:
    """Render an MCP payload as a Markdown PR comment."""
    is_github = platform == "github"

    # 1. Header
    gate = payload.get("gate") or {}
    if not isinstance(gate, dict):
        gate = {}
    decision = str(gate.get("decision") or "unknown").lower()
    pass_icon = "✅"
    fail_icon = "❌"

    if decision == "pass":
        title = f"{pass_icon} Accessibility Gate: PASS"
    else:
        title = f"{fail_icon} Accessibility Gate: FAIL"

    lines = [f"# {title}", ""]

    # 2. Summary Table
    counts = gate.get("counts") or {}
    if not isinstance(counts, dict):
        counts = {}
    deltas = gate.get("deltas") or {}
    if not isinstance(deltas, dict):
        deltas = {}
    fail_on = gate.get("fail_on") or "serious"

    lines.append("| Metric | Value | Delta |")
    lines.append("|:---|:---|:---|")
    lines.append(f"| **Fail Threshold** | {_format_code_span(fail_on)} | - |")

    # Sort severities for consistent display
    severities = ["critical", "serious", "moderate", "minor", "info"]
    has_counts = False
    for sev in severities:
        if sev in counts:
            has_counts = True
            count = counts[sev]
            delta = deltas.get(sev, 0)
            delta_str = f"{delta:+d}" if isinstance(delta, int) and delta != 0 else "-"
            lines.append(f"| {sev.title()} | {count} | {delta_str} |")

    if not has_counts:
        lines.append("| Findings | 0 | - |")

    lines.append("")

    # 3. Blocking Findings (Top N)
    blocking = payload.get("blocking") or []
    if not isinstance(blocking, list):
        blocking = []
    if blocking and top > 0:
        lines.append("## 🚫 Blocking Findings")
        if len(blocking) > top:
            lines.append(f"_Showing first {top} of {len(blocking)} violations_")

        severity_rank = {k: i for i, k in enumerate(reversed(severities))}

        def sort_key(item):
            if not isinstance(item, dict):
                return (0, "")
            s = str(item.get("severity") or "info").lower()
            r = severity_rank.get(s, 0)
            return (-r, str(item.get("id") or ""))

        sorted_blocking = sorted((b for b in blocking if isinstance(b, dict)), key=sort_key)

        for item in sorted_blocking[:top]:
            fid = _escape_md(item.get("id") or "UNKNOWN")
            severity = _escape_md(str(item.get("severity") or "info").upper())
            msg = _escape_md(item.get("message") or "No message provided")
            loc = item.get("location") or "Unknown location"
            hint = item.get("help_hint")
            safe_url = _safe_http_url(item.get("help_url"))

            if is_github:
                header = f"### [{severity}] {fid}"
            else:
                header = f"### {severity}: {fid}"

            lines.append(header)
            lines.append(f"> {msg}")
            lines.append("")
            lines.append(f"- **Location**: {_format_code_span(loc)}")
            if hint:
                lines.append(f"- **Fix**: {_escape_md(hint)}")
            if safe_url:
                lines.append(f"- **Docs**: [Read Guidance]({safe_url})")
            lines.append("")

    # 4. Artifacts
    artifacts = payload.get("artifacts") or []
    if not isinstance(artifacts, list):
        artifacts = []
    if artifacts:
        lines.append("## 📦 Artifacts")
        lines.append("| Kind | SHA256 Hash |")
        lines.append("|:---|:---|")
        for art in artifacts:
            if not isinstance(art, dict):
                continue
            kind = _escape_md(art.get("kind") or "unknown")
            sha = str(art.get("sha256") or "unknown")
            short_sha = sha[:12] + "..." if len(sha) > 12 else sha
            lines.append(f"| {kind} | {_format_code_span(short_sha)} |")
        lines.append("")

    # 5. Footer
    tool_ver = _escape_md(payload.get("tool_version") or "unknown")
    sha = payload.get("commit_sha")
    run_id_raw = payload.get("run_id") or ""
    run_id = str(run_id_raw).split("-")[-1] if run_id_raw else ""

    footer_parts = [f"Generated by **a11y-ci v{tool_ver}**"]
    if sha:
        footer_parts.append(f"Commit: {_format_code_span(str(sha)[:7])}")
    if run_id:
        footer_parts.append(f"Run: {_format_code_span(run_id)}")

    lines.append("---")
    lines.append(" | ".join(footer_parts))

    return "\n".join(lines)
