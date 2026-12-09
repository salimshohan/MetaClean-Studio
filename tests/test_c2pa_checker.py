"""Tests for C2PA inspection status classification."""

from pathlib import Path

from app.engine.c2pa_checker import C2PAStatus, _parse_manifest_store, inspect_c2pa


def test_c2pa_missing_manifest(sample_jpeg: Path) -> None:
    rep = inspect_c2pa(sample_jpeg)
    assert rep.status == C2PAStatus.MISSING_MANIFEST
    assert rep.has_manifest is False


def test_c2pa_distinguishes_invalid_vs_untrusted_vs_verified(tmp_path: Path) -> None:
    dummy = tmp_path / "dummy.jpg"
    base_manifest = {
        "active_manifest": "urn:uuid:test",
        "manifests": {
            "urn:uuid:test": {
                "claim_generator": "TestGen/1.0",
                "signature_info": {"issuer": "Test CA", "common_name": "Signer"},
                "assertions": [
                    {
                        "label": "c2pa.actions",
                        "data": {"actions": [{"action": "c2pa.created"}]},
                    }
                ],
            }
        },
    }

    untrusted = dict(base_manifest, validation_status=[{"code": "signingCredential.untrusted"}])
    rep_untrusted = _parse_manifest_store(untrusted, dummy, "test")
    assert rep_untrusted.status == C2PAStatus.UNTRUSTED_SIGNER
    assert rep_untrusted.signature_valid is True
    assert rep_untrusted.signer_trusted is False

    invalid = dict(base_manifest, validation_status=[{"code": "assertion.dataHash.mismatch"}])
    rep_invalid = _parse_manifest_store(invalid, dummy, "test")
    assert rep_invalid.status == C2PAStatus.INVALID_SIGNATURE
    assert rep_invalid.signature_valid is False

    verified = dict(base_manifest, validation_status=[{"code": "signingCredential.trusted"}])
    rep_verified = _parse_manifest_store(verified, dummy, "test")
    assert rep_verified.status == C2PAStatus.VERIFIED
    assert rep_verified.signature_valid is True
    assert rep_verified.signer_trusted is True
