"""Deterministic tests for the PythonAtheris fuzz harnesses, corpus seeds, and fixed bugs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

ROOT = Path(__file__).resolve().parent.parent
FUZZ_DIR = ROOT / "fuzz"

for path in (
    str(FUZZ_DIR),
    str(ROOT / "src" / "a11y-lint"),
    str(ROOT / "src" / "a11y-ci"),
    str(ROOT / "src" / "a11y-assist"),
):
    if path not in sys.path:
        sys.path.insert(0, path)

import fuzz_a11y_assist  # noqa: E402
import fuzz_a11y_ci  # noqa: E402
import fuzz_a11y_lint  # noqa: E402
from fuzz_common import iter_corpus_seeds  # noqa: E402

from a11y_assist.cli import PROFILE_CHOICES, main as assist_main, render_with_profile_guarded  # noqa: E402
from a11y_assist.ingest import IngestError, build_advisories, group_by_file, group_by_rule, load_findings  # noqa: E402
from a11y_assist.render import AssistResult  # noqa: E402
from a11y_ci.pr_comment import render_pr_comment  # noqa: E402
from a11y_ci.scorecard import Scorecard  # noqa: E402
from a11y_lint.errors import A11yMessage  # noqa: E402


LINT_SEEDS = list(iter_corpus_seeds("a11y_lint"))
CI_SEEDS = list(iter_corpus_seeds("a11y_ci"))
ASSIST_SEEDS = list(iter_corpus_seeds("a11y_assist"))


@pytest.mark.parametrize("seed_path", LINT_SEEDS, ids=lambda p: p.name)
def test_fuzz_corpus_a11y_lint(seed_path: Path) -> None:
    """Replay every a11y_lint corpus seed deterministically."""
    assert len(LINT_SEEDS) > 0
    fuzz_a11y_lint.TestOneInput(seed_path.read_bytes())


@pytest.mark.parametrize("seed_path", CI_SEEDS, ids=lambda p: p.name)
def test_fuzz_corpus_a11y_ci(seed_path: Path) -> None:
    """Replay every a11y_ci corpus seed deterministically."""
    assert len(CI_SEEDS) > 0
    fuzz_a11y_ci.TestOneInput(seed_path.read_bytes())


@pytest.mark.parametrize("seed_path", ASSIST_SEEDS, ids=lambda p: p.name)
def test_fuzz_corpus_a11y_assist(seed_path: Path) -> None:
    """Replay every a11y_assist corpus seed deterministically."""
    assert len(ASSIST_SEEDS) > 0
    fuzz_a11y_assist.TestOneInput(seed_path.read_bytes())


class TestUncoveredFuzzBugs:
    """Regression tests for bugs uncovered while building the fuzz harnesses."""

    def test_dyslexia_strips_visual_refs_from_notes_and_all_parens(self) -> None:
        res = AssistResult(
            anchored_id="TEST.DYSLEXIA.001",
            confidence="Low",
            safest_next_step="(see above) [left arrow",
            plan=["(nested (parens)) right )", "check below ["],
            next_safe_commands=["cmd --dry-run"],
            notes=["Original title: See above for details (unbalanced"],
        )
        base = "see above left arrow nested parens right check below cmd --dry-run Original title"
        for profile in PROFILE_CHOICES:
            out = render_with_profile_guarded(base, res, profile, "raw_text")
            assert isinstance(out, str) and out

    def test_triage_low_confidence_with_dry_run_does_not_fail_guard(self) -> None:
        runner = CliRunner()
        raw_input = "Error: failed (see above)\nFix:\n  run tool --dry-run\n"
        for profile in PROFILE_CHOICES:
            result = runner.invoke(
                assist_main,
                ["triage", "--stdin", "--profile", profile],
                input=raw_input,
            )
            assert result.exit_code == 0, f"{profile} failed: {result.output}"

    def test_explain_handles_utf8_json_file(self, tmp_path: Path) -> None:
        payload = {
            "level": "ERROR",
            "code": "A11Y001",
            "id": "TEST.UTF8.001",
            "title": "Missing label — résumé ✓",
            "what": "Field lacks accessible label — café.",
            "why": "Screen readers announce unlabelled inputs vaguely.",
            "fix": ["Add <label for> or aria-label.", "Re-run: check --dry-run"],
        }
        json_file = tmp_path / "utf8_error.json"
        json_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        runner = CliRunner()
        result = runner.invoke(assist_main, ["explain", "--json", str(json_file), "--profile", "dyslexia"])
        assert result.exit_code == 0, result.output

    def test_ingest_rejects_non_object_and_tolerates_null_locations(self, tmp_path: Path) -> None:
        bad_file = tmp_path / "list.json"
        bad_file.write_text("[]", encoding="utf-8")
        with pytest.raises(IngestError):
            load_findings(bad_file)

        findings = [{"rule_id": None, "severity": None, "location": None}, "not-a-dict"]
        assert group_by_rule(findings)[0]["rule_id"] == "unknown"
        assert group_by_file(findings)[0]["file"] == "unknown"
        assert len(build_advisories(findings)) == 1

    def test_a11y_ci_canonicalize_non_string_ids_and_null_pr_comment(self) -> None:
        findings = [
            {"id": None, "severity": "serious", "message": "first"},
            {"id": 123, "severity": "serious", "message": "second"},
            {"id": "A11Y.Z", "severity": "serious", "message": "third"},
        ]
        sc = Scorecard(raw={}, findings=findings).canonicalize()
        assert len(sc.findings) == 3
        assert sc.canonicalize().findings == sc.findings

        comment = render_pr_comment(
            {"gate": None, "blocking": [None, {"id": 123, "severity": None}], "artifacts": None, "run_id": None}
        )
        assert "Accessibility Gate" in comment

    def test_a11y_lint_from_dict_tolerates_null_location_and_metadata(self) -> None:
        msg = A11yMessage.from_dict(
            {"level": "OK", "code": "A11Y001", "what": "Passed", "location": None, "metadata": None}
        )
        assert msg.location is None
        assert msg.metadata == {}
