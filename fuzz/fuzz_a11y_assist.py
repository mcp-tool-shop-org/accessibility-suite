#!/usr/bin/env python3
"""PythonAtheris harness for ``a11y_assist`` raw parsing, profiles, guard, and ingest."""

from __future__ import annotations

import json
import sys

try:
    import atheris
except ImportError:  # pragma: no cover - exercised on Windows / macOS
    atheris = None  # type: ignore[assignment]

from fuzz_common import FallbackFuzzedDataProvider, instrument

with instrument(__name__ == "__main__"):
    from a11y_assist.cli import PROFILE_CHOICES, render_with_profile_guarded
    from a11y_assist.from_cli_error import assist_from_cli_error
    from a11y_assist.ingest import (
        IngestResult,
        build_advisories,
        canonicalize,
        group_by_file,
        group_by_rule,
        render_text_summary,
    )
    from a11y_assist.parse_raw import parse_raw
    from a11y_assist.render import AssistResult, to_response_dict


def _make_fdp(data: bytes):
    if atheris is not None:
        return atheris.FuzzedDataProvider(data)
    return FallbackFuzzedDataProvider(data)


def check_a11y_assist(data: bytes) -> None:
    """Property checks for a11y_assist raw parsing, guarded profiles, and ingest."""
    fdp = _make_fdp(data)
    mode = fdp.ConsumeIntInRange(0, 2)

    if mode == 0:
        # Raw CLI text -> parse_raw -> AssistResult -> all 5 guarded profiles
        text = fdp.ConsumeUnicodeNoSurrogates(512)
        err_id, status, blocks = parse_raw(text)
        assert status in ("OK", "WARN", "ERROR", "UNKNOWN")
        confidence = "Medium" if err_id else "Low"
        fix_lines = blocks.get("Fix:", [])
        plan = fix_lines[:] if fix_lines else [
            "Re-run the command with increased verbosity/logging.",
            "Update the tool to emit (ID: ...) and What/Why/Fix blocks.",
        ]
        safe_cmds = [] if confidence == "Low" else [line for line in plan if "--dry-run" in line][:3]
        notes = [] if err_id else ["No (ID: ...) found."]
        res = AssistResult(
            anchored_id=err_id,
            confidence=confidence,
            safest_next_step="Follow the tool's Fix steps, starting with the least risky check.",
            plan=plan,
            next_safe_commands=safe_cmds,
            notes=notes,
        )
        for profile in PROFILE_CHOICES:
            rendered = render_with_profile_guarded(text, res, profile, "raw_text")
            assert isinstance(rendered, str) and len(rendered) > 0
        return

    if mode == 1:
        # Adversarial AssistResult strings -> all 5 guarded profiles must never trigger GuardViolation
        s1 = fdp.ConsumeUnicodeNoSurrogates(128)
        s2 = fdp.ConsumeUnicodeNoSurrogates(128)
        s3 = fdp.ConsumeUnicodeNoSurrogates(128)
        conf = fdp.PickValueInList(["High", "Medium", "Low"])
        cmds = ["tool check --dry-run", "$  tool validate"] if fdp.ConsumeBool() else []
        res = AssistResult(
            anchored_id="TEST.FUZZ.001" if conf != "Low" else None,
            confidence=conf,
            safest_next_step=s1,
            plan=[s1, s2, s3],
            next_safe_commands=cmds,
            notes=[f"Original title: {s1}", s2],
        )
        base_text = f"{s1} {s2} {s3} tool check --dry-run tool validate"
        for profile in PROFILE_CHOICES:
            rendered = render_with_profile_guarded(base_text, res, profile, "cli_error_json")
            assert isinstance(rendered, str)
        _ = to_response_dict(res)
        return

    # Mode 2: assist_from_cli_error + ingest canonicalize/grouping on arbitrary JSON
    raw = fdp.ConsumeUnicodeNoSurrogates(512)
    try:
        obj = json.loads(raw)
    except (ValueError, RecursionError):
        return

    try:
        _ = canonicalize(obj)
    except ValueError as exc:
        # Non-finite numbers and non-JSON types are rejected via ValueError by design.
        _ = exc

    if isinstance(obj, dict):
        res = assist_from_cli_error(obj)
        for profile in PROFILE_CHOICES:
            _ = render_with_profile_guarded(raw, res, profile, "cli_error_json")
        findings = obj.get("findings")
        if isinstance(findings, list):
            _ = group_by_rule(findings)
            _ = group_by_file(findings)
            _ = build_advisories(findings)
        summary_res = IngestResult(
            source_engine=str(obj.get("engine", "unknown")),
            source_version=str(obj.get("version", "unknown")),
            ingested_at="2026-12-08T00:00:00+00:00",
            target=obj.get("target") if isinstance(obj.get("target"), dict) else {},
            summary=obj.get("summary") if isinstance(obj.get("summary"), dict) else {},
            by_rule=[],
            top_files=[],
            findings=[],
        )
        _ = render_text_summary(summary_res)


def TestOneInput(data: bytes) -> None:
    check_a11y_assist(data)


def main() -> int:
    if atheris is None:
        print("atheris is not installed; run pytest tests/test_fuzz_corpus.py instead.", file=sys.stderr)
        return 2
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":
    sys.exit(main())
