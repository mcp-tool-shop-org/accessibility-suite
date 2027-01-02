"""Tests for the gate module."""

from datetime import date, timedelta
from pathlib import Path
import json

import pytest


from a11y_ci.allowlist import Allowlist
from a11y_ci.gate import gate
from a11y_ci.scorecard import Scorecard

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def active_allowlist(tmp_path):
    template = (FIX / "allowlist_ok.json").read_text()
    expires = (date.today() + timedelta(days=30)).isoformat()
    data = json.loads(template.replace("{{expires}}", expires))
    path = tmp_path / "allowlist.json"
    path.write_text(json.dumps(data))
    return Allowlist.load(str(path)), expires


class TestGateBasic:
    """Basic gate tests without baseline."""

    def test_gate_passes_without_serious(self):
        """Gate passes when no findings at/above threshold."""
        current = Scorecard.load(str(FIX / "current_ok.json"))
        result = gate(current=current, baseline=None, fail_on="serious", allowlist=None)
        assert result.ok
        assert result.current_blocking_ids == []

    def test_gate_fails_on_serious_in_current(self):
        """Gate fails when current has findings at/above threshold."""
        current = Scorecard.load(str(FIX / "current_fail.json"))
        result = gate(current=current, baseline=None, fail_on="serious", allowlist=None)
        assert not result.ok
        assert "Current run has" in " ".join(result.reasons)
        assert "CLI.COLOR.ONLY" in result.current_blocking_ids

    def test_gate_passes_when_below_threshold(self):
        """Gate passes when findings are below the threshold."""
        current = Scorecard.load(str(FIX / "current_fail.json"))
        # fail_on=critical means serious is allowed
        result = gate(current=current, baseline=None, fail_on="critical", allowlist=None)
        assert result.ok


class TestGateWithBaseline:
    """Gate tests with baseline comparison."""

    def test_gate_regression_vs_baseline_counts_and_ids(self):
        """Gate fails on regression from baseline."""
        baseline = Scorecard.load(str(FIX / "baseline_ok.json"))
        current = Scorecard.load(str(FIX / "current_regresses.json"))
        result = gate(current=current, baseline=baseline, fail_on="serious", allowlist=None)
        assert not result.ok
        assert result.new_blocking_ids  # new serious+ IDs
        assert "CLI.COLOR.ONLY" in result.new_blocking_ids
        assert "CLI.ERROR.STRUCTURE" in result.new_blocking_ids

    def test_gate_no_regression_when_same(self):
        """Gate passes when current matches baseline."""
        baseline = Scorecard.load(str(FIX / "baseline_ok.json"))
        current = Scorecard.load(str(FIX / "current_ok.json"))
        result = gate(current=current, baseline=baseline, fail_on="serious", allowlist=None)
        assert result.ok


class TestGateWithAllowlist:
    """Gate tests with allowlist."""

    def test_allowlist_suppresses_ids(self, active_allowlist):
        """Allowlist suppresses matching finding IDs."""
        baseline = Scorecard.load(str(FIX / "baseline_ok.json"))
        current = Scorecard.load(str(FIX / "current_fail.json"))
        allow = active_allowlist[0]

        result = gate(current=current, baseline=baseline, fail_on="serious", allowlist=allow)
        # suppression should remove the only serious finding, leaving gate pass
        assert result.ok

    def test_expired_allowlist_is_reported_as_reason(self):
        """Expired allowlist entries cause gate failure."""
        current = Scorecard.load(str(FIX / "current_fail.json"))
        allow = Allowlist.load(str(FIX / "allowlist_expired.json"))
        result = gate(current=current, baseline=None, fail_on="serious", allowlist=allow)
        # Even though it's suppressed, expired allowlist should create a reason
        assert not result.ok
        assert any("expired" in r.lower() for r in result.reasons)


class TestScorecardLoading:
    """Tests for scorecard loading and counts."""

    def test_scorecard_loads_findings(self):
        """Scorecard correctly loads findings."""
        sc = Scorecard.load(str(FIX / "current_ok.json"))
        assert len(sc.findings) == 1
        assert sc.findings[0]["id"] == "CLI.LINE.LENGTH"

    def test_scorecard_counts_from_summary(self):
        """Scorecard uses summary when present."""
        sc = Scorecard.load(str(FIX / "baseline_ok.json"))
        counts = sc.counts()
        assert counts["moderate"] == 1
        assert counts["serious"] == 0

    def test_scorecard_counts_from_findings(self):
        """Scorecard computes counts from findings when no summary."""
        sc = Scorecard.load(str(FIX / "current_regresses.json"))
        counts = sc.counts()
        assert counts["serious"] == 2

    def test_ids_at_or_above(self):
        """ids_at_or_above returns correct finding IDs."""
        sc = Scorecard.load(str(FIX / "current_regresses.json"))
        ids = sc.ids_at_or_above("serious")
        assert "CLI.COLOR.ONLY" in ids
        assert "CLI.ERROR.STRUCTURE" in ids


class TestAllowlistLoading:
    """Tests for allowlist loading and validation."""

    def test_allowlist_loads_entries(self, active_allowlist):
        """Allowlist correctly loads entries."""
        allow = active_allowlist[0]
        assert len(allow.entries) == 1
        assert allow.entries[0].id == "CLI.COLOR.ONLY"
        assert allow.entries[0].expires == active_allowlist[1]
        expiry = date.fromisoformat(active_allowlist[1])
        assert not allow.expired_entries(today=expiry)
        assert allow.expired_entries(today=expiry + timedelta(days=1)) == allow.entries

    def test_allowlist_suppressed_ids(self, active_allowlist):
        """suppressed_ids returns correct set."""
        allow = active_allowlist[0]
        assert "CLI.COLOR.ONLY" in allow.suppressed_ids()

    def test_allowlist_expired_entries(self):
        """expired_entries detects expired suppressions."""
        allow = Allowlist.load(str(FIX / "allowlist_expired.json"))
        expired = allow.expired_entries()
        assert len(expired) == 1
        assert expired[0].id == "CLI.COLOR.ONLY"


def test_high_severity_maps_to_serious_and_distinct_locations_do_not_collapse(tmp_path):
    """[f7185ed2]: 'high'/'medium'/'low' map properly (never downgraded to info) and distinct locations stay distinct."""
    from a11y_ci.severity import normalize_severity

    assert normalize_severity("high") == "serious"
    assert normalize_severity("medium") == "moderate"
    assert normalize_severity("low") == "minor"

    sc_data = {
        "meta": {"tool": "a11y-diagnose", "version": "0.1.0"},
        "findings": [
            {"id": "a11y.img.missing_alt", "severity": "high", "message": "Missing alt", "location": {"path": "a.html", "line": 3}},
            {"id": "a11y.img.missing_alt", "severity": "high", "message": "Missing alt", "location": {"path": "a.html", "line": 9}},
        ],
    }
    sc_path = tmp_path / "diag.scorecard.json"
    sc_path.write_text(json.dumps(sc_data), encoding="utf-8")

    sc = Scorecard.load(str(sc_path))
    assert len(sc.findings) == 2
    assert sc.counts()["serious"] == 2
    assert sc.counts()["info"] == 0

    res = gate(current=sc, baseline=None, fail_on="serious", allowlist=None)
    assert not res.ok
    assert "a11y.img.missing_alt" in res.current_blocking_ids
    assert len(res.current_blocking_findings) == 2
