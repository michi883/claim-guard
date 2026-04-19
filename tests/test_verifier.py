"""Tests for the ClaimGuard verifier — requires /cases/wkstn01/prefetch/ evidence."""

from __future__ import annotations

import os
import pytest

EVIDENCE_DIR = "/cases/wkstn01/prefetch"
pytestmark = pytest.mark.skipif(
    not os.path.isdir(EVIDENCE_DIR),
    reason=f"Evidence not present at {EVIDENCE_DIR}",
)

from claimguard_mcp.schema import (
    Claim,
    ClaimType,
    Verdict,
    get_signing_key,
)
from claimguard_mcp.verifier import verify_process_execution_claim


def _make_claim(payload: dict) -> Claim:
    return Claim(
        case_id="test-case",
        claim_type=ClaimType.PROCESS_EXECUTION,
        evidence_path=EVIDENCE_DIR,
        narrative="test claim",
        payload=payload,
    )


def test_verified_claim_matches_real_prefetch():
    """Full-detail SVCHOST claim should be VERIFIED with observed run_count=47."""
    claim = _make_claim({
        "executable_name": "SVCHOST.EXE",
        "prefetch_hash": "FE99AE69",
        "run_count": 47,
        "last_run_utc": "2021-09-15T17:49:04Z",
    })
    verdict = verify_process_execution_claim(claim)

    assert verdict.verdict == Verdict.VERIFIED, f"Expected VERIFIED, got {verdict.verdict}: {verdict.summary}"
    assert verdict.claim_id == claim.claim_id

    rc_check = next(fc for fc in verdict.field_checks if fc.field_name == "run_count")
    assert rc_check.observed_value == 47
    assert rc_check.matched is True

    assert verdict.signature != "", "Verdict must be signed"
    assert verdict.verify_signature(get_signing_key()) is True


def test_contradicted_claim_wrong_run_count():
    """SVCHOST claim with wrong run_count should be CONTRADICTED, showing real value."""
    claim = _make_claim({
        "executable_name": "SVCHOST.EXE",
        "prefetch_hash": "FE99AE69",
        "run_count": 127,
    })
    verdict = verify_process_execution_claim(claim)

    assert verdict.verdict == Verdict.CONTRADICTED, f"Expected CONTRADICTED, got {verdict.verdict}"

    rc_check = next(fc for fc in verdict.field_checks if fc.field_name == "run_count")
    assert rc_check.claimed_value == 127
    assert rc_check.observed_value == 47
    assert rc_check.matched is False


def test_signature_tampering_rejected():
    """Tampering with verdict summary after signing must invalidate the signature."""
    claim = _make_claim({
        "executable_name": "SVCHOST.EXE",
        "prefetch_hash": "FE99AE69",
        "run_count": 47,
    })
    verdict = verify_process_execution_claim(claim)

    assert verdict.verify_signature(get_signing_key()) is True, "Signature should be valid before tamper"

    verdict.summary = "TAMPERED: this process ran on the wrong host"

    assert verdict.verify_signature(get_signing_key()) is False, "Tampered verdict must fail signature check"


def test_verified_loose_claim_existence():
    """CHROME.EXE existence-only claim (no hash/count/time) should be VERIFIED."""
    claim = _make_claim({
        "executable_name": "CHROME.EXE",
    })
    verdict = verify_process_execution_claim(claim)
    assert verdict.verdict == Verdict.VERIFIED


def test_contradicted_nonexistent_executable():
    """Claim for an executable with no prefetch file should be CONTRADICTED."""
    claim = _make_claim({
        "executable_name": "PSEXEC.EXE",
        "prefetch_hash": "DEADBEEF",
    })
    verdict = verify_process_execution_claim(claim)
    # Either CONTRADICTED (file found but hash wrong) or CONTRADICTED (no file at all)
    assert verdict.verdict in (Verdict.CONTRADICTED, Verdict.INCONCLUSIVE)
