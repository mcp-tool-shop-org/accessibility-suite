#!/usr/bin/env python3
"""PythonAtheris harness for ``a11y_ci`` scorecard, allowlist, gate, and PR comments."""

from __future__ import annotations

import json
import sys
from datetime import date

try:
    import atheris
except ImportError:  # pragma: no cover - exercised on Windows / macOS
    atheris = None  # type: ignore[assignment]

from fuzz_common import FallbackFuzzedDataProvider, instrument

with instrument(__name__ == "__main__"):
    from a11y_ci.allowlist import Allowlist, AllowlistEntry
    from a11y_ci.gate import gate
    from a11y_ci.mcp_payload import build_mcp_payload
    from a11y_ci.pr_comment import render_pr_comment
    from a11y_ci.report import get_json_report, render_text_report
    from a11y_ci.scorecard import Scorecard, compute_fingerprint, finding_id
    from a11y_ci.severity import SEVERITY_ORDER, is_at_least, normalize_severity, severity_rank


def _make_fdp(data: bytes):
    if atheris is not None:
        return atheris.FuzzedDataProvider(data)
    return FallbackFuzzedDataProvider(data)


def _fuzz_findings(fdp) -> list[dict]:
    sevs = SEVERITY_ORDER + ["warning", "error", "UNKNOWN", "", fdp.ConsumeUnicodeNoSurrogates(12)]
    findings = []
    for _ in range(fdp.ConsumeIntInRange(0, 6)):
        item: dict = {"severity": fdp.PickValueInList(sevs)}
        id_kind = fdp.ConsumeIntInRange(0, 4)
        if id_kind == 0:
            item["id"] = fdp.ConsumeUnicodeNoSurrogates(24)
        elif id_kind == 1:
            item["rule_id"] = fdp.ConsumeUnicodeNoSurrogates(24)
        elif id_kind == 2:
            item["id"] = None
        elif id_kind == 3:
            item["id"] = fdp.ConsumeIntInRange(-10, 100)
        if fdp.ConsumeBool():
            item["message"] = fdp.ConsumeUnicodeNoSurrogates(64)
        if fdp.ConsumeBool():
            item["location"] = {"path": fdp.ConsumeUnicodeNoSurrogates(32), "line": fdp.ConsumeIntInRange(1, 500)}
        if fdp.ConsumeBool():
            item["fingerprint"] = fdp.ConsumeUnicodeNoSurrogates(16)
        findings.append(item)
    return findings


def check_a11y_ci(data: bytes) -> None:
    """Property checks for a11y_ci canonicalization, gating, allowlist, and reporting."""
    fdp = _make_fdp(data)
    mode = fdp.ConsumeIntInRange(0, 2)

    if mode == 0:
        cur_findings = _fuzz_findings(fdp)
        base_findings = _fuzz_findings(fdp)
        fail_on = fdp.PickValueInList(SEVERITY_ORDER)

        cur = Scorecard(raw={"meta": {"tool": "fuzz"}, "findings": cur_findings}, findings=cur_findings).canonicalize()
        # Idempotence of canonicalization
        cur2 = cur.canonicalize()
        assert cur.findings == cur2.findings, "Scorecard.canonicalize is not idempotent"

        base = Scorecard(raw={"meta": {"tool": "fuzz"}, "findings": base_findings}, findings=base_findings).canonicalize()

        entries = []
        for idx in range(fdp.ConsumeIntInRange(0, 3)):
            fid = finding_id(cur.findings[0]) if cur.findings and fdp.ConsumeBool() else fdp.ConsumeUnicodeNoSurrogates(16)
            entries.append(
                AllowlistEntry(
                    id=fid,
                    kind="fingerprint" if fdp.ConsumeBool() else "id",
                    expires=fdp.PickValueInList(["2020-01-01", "2099-12-31", "bad-date", "2025-02-30"]),
                    reason="fuzz allowlist test",
                    owner="fuzz",
                )
            )
        allowlist = Allowlist(entries=entries)
        _ = allowlist.expired_entries(today=date(2026, 12, 8))
        _ = allowlist.active_entries(today=date(2026, 12, 8))

        res = gate(current=cur, baseline=base if fdp.ConsumeBool() else None, fail_on=fail_on, allowlist=allowlist)
        assert res.ok == (len(res.reasons) == 0)

        payload = build_mcp_payload(res, cur, fail_on, [])
        _ = render_pr_comment(payload, platform="github" if fdp.ConsumeBool() else "ado", top=fdp.ConsumeIntInRange(0, 5))
        _ = render_text_report(res, top=fdp.ConsumeIntInRange(0, 5))
        _ = get_json_report(res)
        return

    if mode == 1:
        # Arbitrary JSON passed into render_pr_comment must never crash
        raw = fdp.ConsumeUnicodeNoSurrogates(512)
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            return
        if isinstance(obj, dict):
            rendered = render_pr_comment(obj, platform="github" if fdp.ConsumeBool() else "ado", top=fdp.ConsumeIntInRange(0, 10))
            assert isinstance(rendered, str)
        return

    # Mode 2: Severity normalization and fingerprint stability
    s1 = fdp.ConsumeUnicodeNoSurrogates(24)
    s2 = fdp.ConsumeUnicodeNoSurrogates(24)
    n1 = normalize_severity(s1)
    assert n1 in SEVERITY_ORDER
    assert severity_rank(n1) >= 0
    _ = is_at_least(s1, s2)
    fp = compute_fingerprint({"id": s1, "message": s2, "location": None})
    assert len(fp) == 64


def TestOneInput(data: bytes) -> None:
    check_a11y_ci(data)


def main() -> int:
    if atheris is None:
        print("atheris is not installed; run pytest tests/test_fuzz_corpus.py instead.", file=sys.stderr)
        return 2
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":
    sys.exit(main())
