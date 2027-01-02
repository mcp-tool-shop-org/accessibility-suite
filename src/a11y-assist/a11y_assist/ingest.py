"""Ingest command for a11y-evidence-engine findings.

Takes findings.json from a11y-evidence-engine and produces:
- ingest-summary.json: Normalized stats and grouping
- advisories.json: Fix-oriented tasks with evidence links
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __version__

# Default fix guidance per rule
DEFAULT_GUIDANCE: Dict[str, Tuple[str, str]] = {
    "html.document.missing_lang": (
        "Add language attribute to document",
        'Add lang="en" (or correct locale) to the <html> element.',
    ),
    "html.img.missing_alt": (
        "Add alt text to images",
        'Add a meaningful alt attribute, or mark decorative images with alt="" and role="presentation".',
    ),
    "html.form_control.missing_label": (
        "Associate labels with form controls",
        "Add <label for> association, or use aria-label/aria-labelledby.",
    ),
    "html.interactive.missing_name": (
        "Add accessible names to interactive elements",
        "Ensure text content, aria-label, aria-labelledby, or title attribute is present.",
    ),
}


@dataclass
class IngestResult:
    """Result of ingesting findings."""

    source_engine: str
    source_version: str
    ingested_at: str
    target: Dict[str, Any]
    summary: Dict[str, int]
    by_rule: List[Dict[str, Any]]
    top_files: List[Dict[str, Any]]
    findings: List[Dict[str, Any]]
    provenance_verified: bool = False
    provenance_errors: List[str] = field(default_factory=list)


def load_findings(findings_path: Path) -> Dict[str, Any]:
    """Load and validate findings.json structure."""
    if not findings_path.exists():
        raise IngestError(f"Findings file not found: {findings_path}")

    try:
        with open(findings_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise IngestError(f"Invalid JSON in findings file: {e}")

    # Basic validation
    if not isinstance(data, dict):
        raise IngestError("Findings file root must be a JSON object")

    required = ["engine", "version", "summary", "findings"]
    missing = [k for k in required if k not in data]
    if missing:
        raise IngestError(f"Missing required fields: {missing}")

    if not isinstance(data["findings"], list):
        raise IngestError("'findings' must be an array")
    if not isinstance(data["summary"], dict):
        raise IngestError("'summary' must be an object")
    if "target" in data and data["target"] is not None and not isinstance(data["target"], dict):
        raise IngestError("'target' must be an object")

    return data


REQUIRED_PROVENANCE_FIELDS = ("finding_id", "rule_id", "severity", "message", "location")


def _resolve_contained_bundle_path(base_dir: Path, ref_path: str) -> Path:
    """Resolve an evidence_ref path strictly inside ``base_dir``, rejecting traversal and symlinks."""
    if "\x00" in ref_path:
        raise ValueError("NUL byte in evidence_ref path")
    normalized = ref_path.replace("\\", "/")
    raw = Path(normalized)
    if raw.is_absolute() or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValueError(f"Absolute evidence_ref path rejected: {ref_path}")
    if ".." in raw.parts:
        raise ValueError(f"Path traversal rejected in evidence_ref: {ref_path}")

    resolved_base = base_dir.resolve()
    cursor = base_dir
    for part in raw.parts:
        if part in ("", "."):
            continue
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"Symlink rejected in evidence_ref: {ref_path}")

    resolved_target = cursor.resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise ValueError(f"evidence_ref escapes bundle directory: {ref_path}")
    return resolved_target


def verify_provenance(
    finding: Dict[str, Any], base_dir: Path
) -> Tuple[bool, Optional[str]]:
    """Verify provenance for a single finding.

    Returns (success, error_message).
    """
    if not isinstance(finding, dict):
        return False, "unknown: Finding must be a JSON object"

    evidence_ref = finding.get("evidence_ref")
    if not isinstance(evidence_ref, dict) or not evidence_ref:
        return False, f"{finding.get('finding_id', 'unknown')}: Missing evidence_ref"

    # Confine and verify all referenced files strictly inside base_dir
    resolved_paths: Dict[str, Path] = {}
    for key in ["record", "digest", "envelope"]:
        ref_path = evidence_ref.get(key)
        if not isinstance(ref_path, str) or not ref_path:
            return False, f"{finding.get('finding_id')}: Missing {key} reference"

        try:
            full_path = _resolve_contained_bundle_path(base_dir, ref_path)
        except ValueError as exc:
            return False, f"{finding.get('finding_id')}: {exc}"

        if not full_path.exists() or not full_path.is_file():
            return False, f"{finding.get('finding_id')}: File not found: {ref_path}"
        resolved_paths[key] = full_path

    # Verify digest matches canonical evidence
    try:
        record_path = resolved_paths["record"]
        digest_path = resolved_paths["digest"]

        with open(record_path, "r", encoding="utf-8") as f:
            record = json.load(f)
        with open(digest_path, "r", encoding="utf-8") as f:
            digest_record = json.load(f)

        # Extract evidence from record
        prov = record.get("prov.record.v0.1", {})
        outputs = prov.get("outputs", [])
        if not outputs:
            return False, f"{finding.get('finding_id')}: No outputs in record"

        evidence = outputs[0].get("artifact.v0.1", {}).get("content")
        if evidence is None:
            return False, f"{finding.get('finding_id')}: No evidence content in record"

        # Extract expected digest
        digest_prov = digest_record.get("prov.record.v0.1", {})
        digest_outputs = digest_prov.get("outputs", [])
        if not digest_outputs:
            return False, f"{finding.get('finding_id')}: No outputs in digest record"

        digest = digest_outputs[0]["artifact.v0.1"]["digest"]
        expected_digest = digest["value"]
        if digest["algorithm"] != "sha256" or not isinstance(expected_digest, str):
            return False, f"{finding.get('finding_id')}: Invalid SHA-256 digest"

        # Compute actual digest using canonical JSON
        canonical = canonicalize(evidence)
        actual_digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        if actual_digest != expected_digest:
            return (
                False,
                f"{finding.get('finding_id')}: Digest mismatch (expected {expected_digest[:16]}..., got {actual_digest[:16]}...)",
            )

        envelope_path = resolved_paths["envelope"]
        envelope = json.loads(envelope_path.read_text(encoding="utf-8"))["mcp.envelope.v0.1"]
        inputs = envelope["provenance"]["prov.record.v0.1"]["inputs"]
        if inputs[0]["artifact.v0.1"]["digest"] != digest:
            return False, f"{finding.get('finding_id')}: Envelope digest mismatch"
        result = envelope["result"]
        if not isinstance(result, dict):
            return False, f"{finding.get('finding_id', 'unknown')}: Invalid envelope result"
        for key in REQUIRED_PROVENANCE_FIELDS:
            if key not in finding:
                return False, f"{finding.get('finding_id', 'unknown')}: Missing required field: {key}"
            if key not in result:
                return False, f"{finding.get('finding_id', 'unknown')}: Missing envelope field: {key}"
            if result[key] != finding[key]:
                return False, f"{finding.get('finding_id')}: Envelope {key} mismatch"
        return True, None

    except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError) as e:
        return False, f"{finding.get('finding_id')}: Error verifying provenance: {e}"


def canonicalize(value: Any) -> str:
    """Canonicalize JSON per prov-spec (sorted keys, no whitespace)."""
    if value is None:
        return "null"

    if isinstance(value, bool):
        return "true" if value else "false"

    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)

    if isinstance(value, (int, float)):
        if isinstance(value, int) or math.isfinite(value):
            return json.dumps(value)
        raise ValueError("Non-finite numbers not allowed")

    if isinstance(value, list):
        items = [canonicalize(item) for item in value]
        return "[" + ",".join(items) + "]"

    if isinstance(value, dict):
        keys = sorted(value.keys(), key=lambda key: key.encode("utf-16-be"))
        pairs = [json.dumps(k, ensure_ascii=False) + ":" + canonicalize(value[k]) for k in keys]
        return "{" + ",".join(pairs) + "}"

    raise ValueError(f"Non-JSON value type: {type(value)}")


def group_by_rule(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group findings by rule_id with counts."""
    counts: Dict[str, Dict[str, Any]] = {}

    for finding in findings:
        if not isinstance(finding, dict):
            continue
        rule_id = str(finding.get("rule_id") or "unknown")
        severity = str(finding.get("severity") or "info")

        if rule_id not in counts:
            counts[rule_id] = {"rule_id": rule_id, "severity": severity, "count": 0}
        counts[rule_id]["count"] += 1

    # Sort by count descending, then rule_id
    return sorted(counts.values(), key=lambda x: (-x["count"], x["rule_id"]))


def group_by_file(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group findings by file with severity counts."""
    file_counts: Dict[str, Dict[str, int]] = {}

    for finding in findings:
        if not isinstance(finding, dict):
            continue
        loc = finding.get("location")
        file_path = str(loc.get("file") or "unknown") if isinstance(loc, dict) else "unknown"
        severity = str(finding.get("severity") or "info")

        if file_path not in file_counts:
            file_counts[file_path] = {"errors": 0, "warnings": 0, "info": 0}

        if severity == "error":
            file_counts[file_path]["errors"] += 1
        elif severity == "warning":
            file_counts[file_path]["warnings"] += 1
        else:
            file_counts[file_path]["info"] += 1

    # Build result sorted by errors desc, then file name
    result = [
        {"file": f, **counts}
        for f, counts in sorted(
            file_counts.items(), key=lambda x: (-x[1]["errors"], x[0])
        )
    ]

    return result[:10]  # Top 10 files


def build_advisories(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build advisories grouped by rule with fix guidance."""
    by_rule: Dict[str, List[Dict[str, Any]]] = {}

    for finding in findings:
        if not isinstance(finding, dict):
            continue
        rule_id = str(finding.get("rule_id") or "unknown")
        if rule_id not in by_rule:
            by_rule[rule_id] = []
        by_rule[rule_id].append(finding)

    advisories = []
    adv_num = 1

    # Sort rules by count descending for priority
    for rule_id in sorted(by_rule.keys(), key=lambda r: -len(by_rule[r])):
        instances = by_rule[rule_id]
        first = instances[0]

        title, fix = DEFAULT_GUIDANCE.get(
            rule_id, (f"Fix {rule_id}", "Review the accessibility issue and apply appropriate fix.")
        )

        advisory = {
            "advisory_id": f"adv-{adv_num:04d}",
            "rule_id": rule_id,
            "severity": first.get("severity", "error"),
            "confidence": first.get("confidence", 0.9),
            "title": title,
            "recommended_fix": fix,
            "instances": [
                {
                    "finding_id": inst.get("finding_id"),
                    "location": inst.get("location"),
                    "evidence_ref": inst.get("evidence_ref"),
                }
                for inst in instances
            ],
        }
        advisories.append(advisory)
        adv_num += 1

    return advisories


def count_severities(findings: List[Dict[str, Any]]) -> Dict[str, int]:
    """Count findings by severity directly from finding records."""
    counts = {"errors": 0, "warnings": 0, "info": 0}
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        severity = finding.get("severity")
        if severity == "error":
            counts["errors"] += 1
        elif severity == "warning":
            counts["warnings"] += 1
        else:
            counts["info"] += 1
    return counts


def ingest(
    findings_path: Path,
    verify_provenance_flag: bool = False,
    min_severity: str = "info",
) -> IngestResult:
    """Ingest findings from a11y-evidence-engine.

    Args:
        findings_path: Path to findings.json
        verify_provenance_flag: If True, verify all provenance bundles
        min_severity: Minimum severity to include (info, warning, error)

    Returns:
        IngestResult with summary and advisories
    """
    data = load_findings(findings_path)
    base_dir = findings_path.parent
    raw_findings = data["findings"]

    # Verify provenance across ALL findings BEFORE any severity filtering
    prov_errors: List[str] = []
    prov_verified = False

    if verify_provenance_flag:
        prov_verified = True
        for idx, finding in enumerate(raw_findings):
            if not isinstance(finding, dict):
                prov_errors.append(f"Finding #{idx}: Expected JSON object")
                prov_verified = False
                continue
            success, error = verify_provenance(finding, base_dir)
            if not success:
                prov_errors.append(error or f"Finding #{idx}: Provenance verification failed")
                prov_verified = False

    # Filter by severity after provenance verification
    severity_order = {"info": 0, "warning": 1, "error": 2}
    min_level = severity_order.get(min_severity, 0)

    filtered_findings = [
        f
        for f in raw_findings
        if isinstance(f, dict) and severity_order.get(f.get("severity", "info"), 0) >= min_level
    ]

    raw_summary = data.get("summary") or {}
    computed_counts = count_severities(raw_findings)
    summary = {**raw_summary, **computed_counts}

    # Build result
    return IngestResult(
        source_engine=data.get("engine", "unknown"),
        source_version=data.get("version", "unknown"),
        ingested_at=datetime.now(timezone.utc).isoformat(),
        target=data.get("target") or {},
        summary=summary,
        by_rule=group_by_rule(filtered_findings),
        top_files=group_by_file(filtered_findings),
        findings=filtered_findings,
        provenance_verified=prov_verified,
        provenance_errors=prov_errors,
    )


def write_ingest_summary(result: IngestResult, out_path: Path) -> None:
    """Write ingest-summary.json."""
    summary = {
        "source_engine": result.source_engine,
        "source_version": result.source_version,
        "ingested_at": result.ingested_at,
        "target": result.target,
        "summary": result.summary,
        "by_rule": result.by_rule,
        "top_files": result.top_files,
    }

    if result.provenance_verified:
        summary["provenance_verified"] = True
    elif result.provenance_errors:
        summary["provenance_verified"] = False
        summary["provenance_errors"] = result.provenance_errors

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)


def write_advisories(result: IngestResult, out_path: Path) -> None:
    """Write advisories.json."""
    advisories = build_advisories(result.findings)

    output = {
        "schema": "a11y-assist/advisories@v0.1",
        "generated_by": {
            "tool": "a11y-assist",
            "command": "ingest",
            "version": __version__,
        },
        "advisories": advisories,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)


def render_text_summary(result: IngestResult) -> str:
    """Render a human-readable summary."""
    lines = []
    target = result.target if isinstance(result.target, dict) else {}
    lines.append(f"Source: {result.source_engine} v{result.source_version}")
    lines.append(f"Target: {target.get('path', 'unknown')}")
    lines.append("")

    s = result.summary if isinstance(result.summary, dict) else {}
    lines.append(
        f"Files scanned: {s.get('files_scanned', 0)}  "
        f"Errors: {s.get('errors', 0)}  "
        f"Warnings: {s.get('warnings', 0)}  "
        f"Info: {s.get('info', 0)}"
    )
    lines.append("")

    if result.by_rule:
        lines.append("By rule:")
        for rule in result.by_rule[:5]:
            lines.append(
                f"  {rule['rule_id']}: {rule['count']} ({rule['severity']})"
            )
        lines.append("")

    if result.top_files:
        lines.append("Top files:")
        for f in result.top_files[:5]:
            lines.append(f"  {f['file']}: {f['errors']} errors, {f['warnings']} warnings")
        lines.append("")

    if result.provenance_verified:
        lines.append("Provenance: VERIFIED")
    elif result.provenance_errors:
        lines.append(f"Provenance: FAILED ({len(result.provenance_errors)} errors)")
        for err in result.provenance_errors[:3]:
            lines.append(f"  - {err}")

    return "\n".join(lines)


class IngestError(Exception):
    """Error during ingest."""

    pass
