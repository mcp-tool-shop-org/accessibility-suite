"""Core policy gate logic.

Rules:
1. Current has any findings at/above fail_on threshold -> FAIL
2. If baseline provided, regression in count at/above threshold -> FAIL
3. If baseline provided, new finding IDs at/above threshold -> FAIL
4. Expired allowlist entries -> FAIL (no permanent exceptions)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from .allowlist import Allowlist
from .severity import (
    is_at_least,
    normalize_severity,
)
from .scorecard import (
    Scorecard,
    finding_id,
)


@dataclass(frozen=True)
class GateResult:
    """Result of a gate evaluation."""

    ok: bool
    reasons: List[str]
    current_blocking_ids: List[str]
    new_blocking_ids: List[str]
    current_counts: Dict[str, int]
    baseline_counts: Optional[Dict[str, int]]
    new_fingerprints: List[str]
    # None supports callers constructing the original ID-only result.
    current_blocking_findings: Optional[List[Dict[str, Any]]] = None


def apply_allowlist(scorecard: Scorecard, allowlist: Allowlist) -> Scorecard:
    """Return a new scorecard with suppressed findings removed."""
    if not allowlist:
        return scorecard
    # Use Allowlist.is_suppressed logic
    filtered = [f for f in scorecard.findings if not allowlist.is_suppressed(f)]
    
    raw = dict(scorecard.raw)
    raw["findings"] = filtered
    raw.pop("summary", None)
    return Scorecard(raw=raw, findings=filtered).canonicalize()


def gate(
    current: Scorecard,
    baseline: Optional[Scorecard],
    fail_on: str = "serious",
    allowlist: Optional[Allowlist] = None,
) -> GateResult:
    """Evaluate the policy gate.

    Args:
        current: Current scorecard to evaluate
        baseline: Optional baseline scorecard for regression detection
        fail_on: Severity threshold (default: serious)
        allowlist: Optional allowlist for suppressions

    Returns:
        GateResult with pass/fail status and reasons
    """
    fail_on = normalize_severity(fail_on)

    reasons: List[str] = []
    
    active_allowlist = None
    
    # Process allowlist first
    if allowlist:
        expired = allowlist.expired_entries()
        if expired:
            reasons.append(
                "Allowlist contains expired entries (must be renewed or removed): "
                + ", ".join([e.id for e in expired])
            )
        # Create active allowlist (exclude expired) to apply filtering
        active_allowlist = allowlist.active_entries()

    # Filter findings (using ONLY active entries)
    if active_allowlist:
        cur = apply_allowlist(current, active_allowlist)
        base = apply_allowlist(baseline, active_allowlist) if baseline else None
    else:
        cur = current
        base = baseline

    # Calculate counts (now deterministic from findings)
    cur_counts = cur.counts()
    base_counts = base.counts() if base else None

    # Evaluate logic...
    # Rule 1: Finding above threshold IS A FAILURE
    blocking = cur.findings_at_or_above(fail_on)
    cur_blocking_ids = sorted({finding_id(f) for f in blocking})
    if cur_blocking_ids:
        reasons.append(f"Current run has {len(cur_blocking_ids)} finding(s) at or above '{fail_on}'.")
    
    # Rule 2: Regression from baseline
    new_blocking_ids: List[str] = []
    new_fingerprints: List[str] = []

    if base:
        # Check for new IDs at/above threshold
        base_blocking_ids = set(base.ids_at_or_above(fail_on))
        new_ids = [bid for bid in cur_blocking_ids if bid not in base_blocking_ids]
        if new_ids:
            new_blocking_ids = sorted(new_ids)
            reasons.append(f"Regression: {len(new_ids)} new finding ID(s) introduced at or above '{fail_on}'.")

        # Check for new Fingerprints at/above threshold (strict regression)
        # We need fingerprints of blocking findings
        # Since findings are canonicalized and sorted, iterating them is fine
        def get_blocking_fingerprints(sc: Scorecard) -> Set[str]:
            return {
                f.get("fingerprint", "")
                for f in sc.findings_at_or_above(fail_on)
                if f.get("fingerprint")
            }
        
        cur_fps = get_blocking_fingerprints(cur)
        base_fps = get_blocking_fingerprints(base)
        new_fps = sorted(cur_fps - base_fps)
        if new_fps:
            # Track new fingerprints for reporting; gate decision stays driven by ID/Count
            # to avoid false positives from line-number drift.
            new_fingerprints = new_fps

        # Check for count increase at threshold (optional but good hygiene)
        def count_at_or_above(counts: Dict[str, int], thr: str) -> int:
            total = 0
            for sev, n in counts.items():
                if is_at_least(sev, thr):
                    total += n
            return total

        cur_total = count_at_or_above(cur_counts, fail_on)
        base_total = count_at_or_above(base_counts, fail_on)
        if cur_total > base_total:
             reasons.append(f"Regression: Count of findings at/above '{fail_on}' increased from {base_total} to {cur_total}.")

    ok = (len(reasons) == 0)
    
    return GateResult(
        ok=ok,
        reasons=reasons,
        current_blocking_ids=cur_blocking_ids,
        new_blocking_ids=new_blocking_ids,
        current_counts=cur_counts,
        baseline_counts=base_counts,
        new_fingerprints=new_fingerprints,
        current_blocking_findings=blocking,
    )
