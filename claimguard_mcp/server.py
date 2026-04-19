"""ClaimGuard MCP server — three tools, stdio transport."""

from __future__ import annotations

import sys
import logging
from typing import Any

from mcp.server.fastmcp import FastMCP

from .schema import (
    Claim,
    ClaimType,
    Verdict,
    VerdictRecord,
    get_signing_key,
)
from .verifier import verify_process_execution_claim

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[claimguard] %(message)s")
log = logging.getLogger(__name__)

mcp = FastMCP("ClaimGuard")

# In-memory stores (per-process lifetime)
_claims: dict[str, Claim] = {}
_verdicts: dict[str, VerdictRecord] = {}


@mcp.tool()
def register_claim(
    case_id: str,
    claim_type: str,
    evidence_path: str,
    narrative: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Register a factual claim for later verification.

    The claim is stored but NOT yet verified. You must call verify_claim next.
    No claim may appear in a verified report until verify_claim has been called
    and returned a signed verdict.

    Args:
        case_id: Identifier for the investigation case.
        claim_type: Type of claim. Currently only "process_execution" is supported.
        evidence_path: Absolute path to the evidence directory (e.g. prefetch folder).
        narrative: Free-text description of what you are claiming.
        payload: Structured claim data. For process_execution, include:
                 executable_name (required), prefetch_hash, run_count, last_run_utc (all optional).

    Returns:
        {"claim_id": str, "status": "registered", "message": str}
    """
    try:
        ct = ClaimType(claim_type)
    except ValueError:
        return {"error": f"Unknown claim_type '{claim_type}'. Supported: process_execution"}

    if ct == ClaimType.PROCESS_EXECUTION and "executable_name" not in payload:
        return {"error": "payload must include 'executable_name' for process_execution claims"}

    claim = Claim(
        case_id=case_id,
        claim_type=ct,
        evidence_path=evidence_path,
        narrative=narrative,
        payload=payload,
    )
    _claims[claim.claim_id] = claim
    log.info("Registered claim %s for case %s (%s)", claim.claim_id, case_id, claim_type)

    return {
        "claim_id": claim.claim_id,
        "status": "registered",
        "message": "Call verify_claim next to obtain a signed verdict.",
    }


@mcp.tool()
def verify_claim(claim_id: str) -> dict[str, Any]:
    """Verify a registered claim against raw evidence bytes.

    ClaimGuard opens the evidence file from scratch, parses it with pyscca,
    and checks every claimed field independently of anything the agent has said.
    The resulting verdict is HMAC-signed with a key the agent never sees.

    Args:
        claim_id: The claim_id returned by register_claim.

    Returns:
        A VerdictRecord dict with fields: verdict, confidence, summary,
        field_checks, matching_prefetch_file, evidence_sha256, signature.
    """
    claim = _claims.get(claim_id)
    if claim is None:
        return {"error": f"claim_id '{claim_id}' not found. Did you call register_claim first?"}

    if claim.claim_type == ClaimType.PROCESS_EXECUTION:
        verdict = verify_process_execution_claim(claim)
    else:
        return {"error": f"No verifier for claim_type '{claim.claim_type}'"}

    _verdicts[claim_id] = verdict
    log.info(
        "Verified claim %s → %s (%s)",
        claim_id,
        verdict.verdict.value,
        verdict.confidence.value,
    )
    return verdict.to_dict()


@mcp.tool()
def get_verified_report(case_id: str) -> dict[str, Any]:
    """Generate a structured report for a case.

    Only claims with valid HMAC-signed verdicts appear in the confirmed or
    contradicted sections. Claims that were registered but never verified are
    placed in the 'rejected' section — they cannot enter the report regardless
    of what the agent asserts.

    Args:
        case_id: The case identifier used when registering claims.

    Returns:
        A report dict with sections: confirmed, contradicted, inconclusive, rejected.
    """
    key = get_signing_key()
    case_claims = [c for c in _claims.values() if c.case_id == case_id]

    confirmed = []
    contradicted = []
    inconclusive = []
    rejected = []

    for claim in case_claims:
        verdict = _verdicts.get(claim.claim_id)
        if verdict is None:
            rejected.append({
                "claim_id": claim.claim_id,
                "narrative": claim.narrative,
                "reason": "Never verified — no signed verdict exists.",
            })
            log.warning("Claim %s rejected: no signed verdict", claim.claim_id)
            continue

        if not verdict.verify_signature(key):
            rejected.append({
                "claim_id": claim.claim_id,
                "narrative": claim.narrative,
                "reason": "Signature validation failed — verdict tampered or key mismatch.",
            })
            log.error("Claim %s rejected: signature tampered", claim.claim_id)
            continue

        entry = {
            "claim_id": claim.claim_id,
            "narrative": claim.narrative,
            "verdict": verdict.verdict.value,
            "confidence": verdict.confidence.value,
            "summary": verdict.summary,
            "field_checks": [
                {
                    "field": fc.field_name,
                    "claimed": fc.claimed_value,
                    "observed": fc.observed_value,
                    "matched": fc.matched,
                    "note": fc.note,
                }
                for fc in verdict.field_checks
            ],
            "matching_prefetch_file": verdict.matching_prefetch_file,
            "evidence_sha256": verdict.evidence_sha256,
            "verified_at": verdict.verified_at,
        }

        if verdict.verdict == Verdict.VERIFIED:
            confirmed.append(entry)
        elif verdict.verdict == Verdict.CONTRADICTED:
            contradicted.append(entry)
        else:
            inconclusive.append(entry)

    log.info(
        "Report for case %s: %d confirmed, %d contradicted, %d inconclusive, %d rejected",
        case_id,
        len(confirmed),
        len(contradicted),
        len(inconclusive),
        len(rejected),
    )

    return {
        "case_id": case_id,
        "confirmed": confirmed,
        "contradicted": contradicted,
        "inconclusive": inconclusive,
        "rejected": rejected,
        "summary": {
            "total_claims": len(case_claims),
            "confirmed": len(confirmed),
            "contradicted": len(contradicted),
            "inconclusive": len(inconclusive),
            "rejected": len(rejected),
        },
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
