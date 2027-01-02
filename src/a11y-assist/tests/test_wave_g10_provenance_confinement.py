"""Wave G10 regression tests for a11y-assist provenance path confinement."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from a11y_assist.ingest import (
    _resolve_contained_bundle_path,
    canonicalize,
    verify_provenance,
)


def _write_valid_bundle(base_dir: Path, subdir: str = "provenance/f1") -> dict:
    """Create a valid provenance bundle inside base_dir and return its finding dict."""
    prov_dir = base_dir / subdir
    prov_dir.mkdir(parents=True, exist_ok=True)

    evidence = {
        "document_ref": "index.html",
        "pointer": "/nodes/1",
        "evidence": {"tagName": "img", "attrs": {}},
    }
    digest_value = hashlib.sha256(canonicalize(evidence).encode("utf-8")).hexdigest()

    finding = {
        "finding_id": "finding-0001",
        "rule_id": "html.img.missing_alt",
        "severity": "error",
        "message": "Image missing alt text.",
        "location": {"file": "index.html", "json_pointer": "/nodes/1"},
        "evidence_ref": {
            "record": f"{subdir}/record.json",
            "digest": f"{subdir}/digest.json",
            "envelope": f"{subdir}/envelope.json",
        },
    }

    record = {
        "prov.record.v0.1": {
            "method_id": "engine.extract.evidence.json_pointer",
            "outputs": [{"artifact.v0.1": {"name": "evidence", "content": evidence}}],
        }
    }
    digest = {
        "prov.record.v0.1": {
            "method_id": "integrity.digest.sha256",
            "outputs": [
                {
                    "artifact.v0.1": {
                        "name": "digest",
                        "digest": {"algorithm": "sha256", "value": digest_value},
                    }
                }
            ],
        }
    }
    envelope = {
        "mcp.envelope.v0.1": {
            "result": finding,
            "provenance": {
                "prov.record.v0.1": {
                    "inputs": [
                        {
                            "artifact.v0.1": {
                                "digest": {"algorithm": "sha256", "value": digest_value}
                            }
                        }
                    ]
                }
            },
        }
    }

    (prov_dir / "record.json").write_text(json.dumps(record), encoding="utf-8")
    (prov_dir / "digest.json").write_text(json.dumps(digest), encoding="utf-8")
    (prov_dir / "envelope.json").write_text(json.dumps(envelope), encoding="utf-8")
    return finding


def test_resolve_contained_bundle_path_allows_valid_relative_paths(tmp_path: Path) -> None:
    target = tmp_path / "provenance" / "record.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}", encoding="utf-8")

    assert _resolve_contained_bundle_path(tmp_path, "provenance/record.json") == target.resolve()
    assert _resolve_contained_bundle_path(tmp_path, "./provenance/record.json") == target.resolve()


@pytest.mark.parametrize(
    "bad_ref,expected_fragment",
    [
        ("../outside.json", "Path traversal"),
        ("provenance/../../outside.json", "Path traversal"),
        ("/etc/passwd", "Absolute"),
        ("C:/Windows/System32/drivers/etc/hosts", "Absolute"),
        (r"D:\secret.json", "Absolute"),
        ("provenance/rec\x00ord.json", "NUL"),
    ],
)
def test_resolve_contained_bundle_path_rejects_escapes(
    tmp_path: Path, bad_ref: str, expected_fragment: str
) -> None:
    with pytest.raises(ValueError, match=expected_fragment):
        _resolve_contained_bundle_path(tmp_path, bad_ref)


def test_verify_provenance_rejects_parent_traversal_even_when_target_exists(
    tmp_path: Path,
) -> None:
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")

    finding = _write_valid_bundle(bundle_dir)
    finding["evidence_ref"]["record"] = "../outside.json"

    ok, err = verify_provenance(finding, bundle_dir)
    assert not ok
    assert err is not None
    assert "Path traversal" in err


def test_verify_provenance_rejects_absolute_path_even_when_target_exists(
    tmp_path: Path,
) -> None:
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    finding = _write_valid_bundle(bundle_dir)
    abs_record = str((bundle_dir / finding["evidence_ref"]["record"]).resolve())
    finding["evidence_ref"]["record"] = abs_record

    ok, err = verify_provenance(finding, bundle_dir)
    assert not ok
    assert err is not None
    assert "Absolute" in err


def test_verify_provenance_rejects_symlinks_escaping_bundle(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")

    finding = _write_valid_bundle(bundle_dir)
    link_path = bundle_dir / "provenance" / "f1" / "linked_record.json"
    try:
        os.symlink(outside, link_path)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this platform")

    finding["evidence_ref"]["record"] = "provenance/f1/linked_record.json"
    ok, err = verify_provenance(finding, bundle_dir)
    assert not ok
    assert err is not None
    assert "Symlink rejected" in err


def test_verify_provenance_rejects_missing_non_string_and_directory_refs(
    tmp_path: Path,
) -> None:
    finding = _write_valid_bundle(tmp_path)
    finding["evidence_ref"]["digest"] = ""
    ok, err = verify_provenance(finding, tmp_path)
    assert not ok
    assert err is not None and "Missing digest reference" in err

    finding = _write_valid_bundle(tmp_path)
    finding["evidence_ref"]["record"] = "provenance/f1"
    ok, err = verify_provenance(finding, tmp_path)
    assert not ok
    assert err is not None and "File not found" in err


def test_verify_provenance_accepts_contained_dot_relative_bundle(tmp_path: Path) -> None:
    finding = _write_valid_bundle(tmp_path)
    for k in ("record", "digest", "envelope"):
        finding["evidence_ref"][k] = "./" + finding["evidence_ref"][k]

    ok, err = verify_provenance(finding, tmp_path)
    assert ok, err
    assert err is None
