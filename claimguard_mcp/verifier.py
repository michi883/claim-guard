"""pyscca-based prefetch verification — independent of MCP transport."""

from __future__ import annotations

import hashlib
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pyscca

from .schema import (
    Claim,
    ClaimType,
    Confidence,
    FieldCheck,
    ProcessExecutionClaim,
    Verdict,
    VerdictRecord,
    get_signing_key,
)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_iso_utc(ts: str) -> datetime:
    """Parse an ISO 8601 string into a UTC-aware datetime."""
    ts = ts.rstrip("Z")
    if "+" in ts:
        ts = ts.split("+")[0]
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _hash_from_filename(filename: str) -> str | None:
    """Extract the 8-char hex hash from a prefetch filename like NAME-AABBCCDD.pf."""
    stem = filename.upper().removesuffix(".PF")
    parts = stem.rsplit("-", 1)
    if len(parts) == 2 and len(parts[1]) == 8:
        return parts[1]
    return None


def _score_candidate(
    pf_path: str,
    claim_payload: ProcessExecutionClaim,
) -> tuple[int, list[FieldCheck], str]:
    """Open a .pf file and score it against the claim payload.

    Returns (match_count, field_checks, observed_hash_hex).
    """
    pf = pyscca.open(pf_path)
    checks: list[FieldCheck] = []
    total_checks = 0

    # executable_name — always checked
    obs_exe = (pf.executable_filename or "").upper()
    claimed_exe = claim_payload.executable_name.upper()
    exe_match = obs_exe == claimed_exe
    checks.append(
        FieldCheck(
            field_name="executable_name",
            claimed_value=claim_payload.executable_name,
            observed_value=pf.executable_filename,
            matched=exe_match,
        )
    )
    total_checks += 1

    # prefetch_hash
    if claim_payload.prefetch_hash is not None:
        obs_hash = format(pf.prefetch_hash, "08X")
        claimed_hash = claim_payload.prefetch_hash.upper()
        hash_match = obs_hash == claimed_hash
        checks.append(
            FieldCheck(
                field_name="prefetch_hash",
                claimed_value=claim_payload.prefetch_hash.upper(),
                observed_value=obs_hash,
                matched=hash_match,
            )
        )
        total_checks += 1

    # run_count
    if claim_payload.run_count is not None:
        obs_rc = pf.run_count
        rc_match = obs_rc == claim_payload.run_count
        checks.append(
            FieldCheck(
                field_name="run_count",
                claimed_value=claim_payload.run_count,
                observed_value=obs_rc,
                matched=rc_match,
            )
        )
        total_checks += 1

    # last_run_utc
    if claim_payload.last_run_utc is not None:
        try:
            obs_dt = pf.get_last_run_time(0)
            if obs_dt is None:
                checks.append(
                    FieldCheck(
                        field_name="last_run_utc",
                        claimed_value=claim_payload.last_run_utc,
                        observed_value=None,
                        matched=False,
                        note="no run timestamps in pf",
                    )
                )
                total_checks += 1
            else:
                # pyscca returns a naive datetime; treat as UTC
                if obs_dt.tzinfo is None:
                    obs_dt_aware = obs_dt.replace(tzinfo=timezone.utc)
                else:
                    obs_dt_aware = obs_dt
                claimed_dt = _parse_iso_utc(claim_payload.last_run_utc)
                delta = abs((obs_dt_aware - claimed_dt).total_seconds())
                tol = claim_payload.last_run_tolerance_seconds
                lr_match = delta <= tol
                checks.append(
                    FieldCheck(
                        field_name="last_run_utc",
                        claimed_value=claim_payload.last_run_utc,
                        observed_value=obs_dt.isoformat(),
                        matched=lr_match,
                        note=f"delta={delta:.1f}s tolerance={tol}s" if not lr_match else "",
                    )
                )
                total_checks += 1
        except Exception as e:
            checks.append(
                FieldCheck(
                    field_name="last_run_utc",
                    claimed_value=claim_payload.last_run_utc,
                    observed_value=None,
                    matched=False,
                    note=str(e),
                )
            )
            total_checks += 1

    matched_count = sum(1 for c in checks if c.matched)
    obs_hash_hex = format(pf.prefetch_hash, "08X")
    return matched_count, checks, obs_hash_hex


def verify_process_execution_claim(claim: Claim) -> VerdictRecord:
    """Verify a ProcessExecutionClaim against raw prefetch evidence."""
    now_utc = datetime.now(timezone.utc).isoformat()
    evidence_dir = Path(claim.evidence_path)

    def _inconclusive(reason: str) -> VerdictRecord:
        vr = VerdictRecord(
            claim_id=claim.claim_id,
            verdict=Verdict.INCONCLUSIVE,
            confidence=Confidence.LOW,
            summary=reason,
            field_checks=[],
            matching_prefetch_file="",
            evidence_sha256="",
            checks_run=0,
            verified_at=now_utc,
        )
        vr.sign(get_signing_key())
        return vr

    if not evidence_dir.is_dir():
        return _inconclusive(f"Evidence path does not exist or is not a directory: {claim.evidence_path}")

    try:
        payload = ProcessExecutionClaim.from_dict(claim.payload)
    except (KeyError, TypeError, ValueError) as e:
        return _inconclusive(f"Invalid claim payload: {e}")

    exe_upper = payload.executable_name.upper()

    # Find candidate files
    candidates: list[Path] = []
    if payload.prefetch_hash is not None:
        exact = evidence_dir / f"{exe_upper}-{payload.prefetch_hash.upper()}.pf"
        if exact.exists():
            candidates = [exact]
        else:
            # Also scan in case casing differs
            for f in evidence_dir.glob("*.pf"):
                h = _hash_from_filename(f.name)
                if (
                    f.name.upper().startswith(exe_upper + "-")
                    and h == payload.prefetch_hash.upper()
                ):
                    candidates = [f]
                    break
    else:
        candidates = sorted(evidence_dir.glob(f"{exe_upper}-*.pf"))
        if not candidates:
            # Case-insensitive fallback
            candidates = [
                f for f in evidence_dir.glob("*.pf")
                if f.name.upper().startswith(exe_upper + "-")
            ]

    if not candidates:
        vr = VerdictRecord(
            claim_id=claim.claim_id,
            verdict=Verdict.CONTRADICTED,
            confidence=Confidence.HIGH,
            summary=(
                f"No prefetch artifact for {payload.executable_name} found; "
                "agent claim cannot be true."
            ),
            field_checks=[],
            matching_prefetch_file="",
            evidence_sha256="",
            checks_run=0,
            verified_at=now_utc,
        )
        vr.sign(get_signing_key())
        return vr

    # If prefetch_hash is specified but no file matched, that's the contradiction
    if payload.prefetch_hash is not None and not candidates:
        vr = VerdictRecord(
            claim_id=claim.claim_id,
            verdict=Verdict.CONTRADICTED,
            confidence=Confidence.HIGH,
            summary=(
                f"Claim specifies hash {payload.prefetch_hash.upper()}; "
                f"no such prefetch file for {payload.executable_name}."
            ),
            field_checks=[],
            matching_prefetch_file="",
            evidence_sha256="",
            checks_run=0,
            verified_at=now_utc,
        )
        vr.sign(get_signing_key())
        return vr

    # Score each candidate; pick the best
    best_score = -1
    best_checks: list[FieldCheck] = []
    best_path: Path | None = None

    for candidate in candidates:
        try:
            score, checks, _ = _score_candidate(str(candidate), payload)
            if score > best_score:
                best_score = score
                best_checks = checks
                best_path = candidate
        except Exception as e:
            print(f"[claimguard] Warning: could not parse {candidate}: {e}", file=sys.stderr)

    if best_path is None:
        return _inconclusive("All candidate prefetch files failed to parse.")

    total_fields = len(best_checks)
    matched_fields = sum(1 for c in best_checks if c.matched)
    sha256 = _sha256_file(str(best_path))

    # Determine verdict
    exe_check = next((c for c in best_checks if c.field_name == "executable_name"), None)
    exe_ok = exe_check is not None and exe_check.matched

    if not exe_ok:
        # Should not happen given our search, but be safe
        verdict = Verdict.INCONCLUSIVE
        confidence = Confidence.LOW
        summary = f"Executable name mismatch in best candidate {best_path.name}."
    elif total_fields == 1:
        # Loose claim: only executable_name checked
        if len(candidates) == 1:
            verdict = Verdict.VERIFIED
            confidence = Confidence.HIGH
            summary = f"{payload.executable_name} execution confirmed via {best_path.name}."
        else:
            verdict = Verdict.VERIFIED
            confidence = Confidence.MEDIUM
            summary = (
                f"{payload.executable_name} execution confirmed; "
                f"{len(candidates)} matching prefetch files found."
            )
    elif matched_fields == total_fields:
        verdict = Verdict.VERIFIED
        confidence = Confidence.HIGH
        summary = f"All {total_fields} claimed fields verified against {best_path.name}."
    else:
        verdict = Verdict.CONTRADICTED
        confidence = Confidence.HIGH
        bad = [c for c in best_checks if not c.matched]
        bad_names = ", ".join(c.field_name for c in bad)
        summary = (
            f"Claim contradicted: field(s) [{bad_names}] do not match evidence "
            f"in {best_path.name}."
        )

    vr = VerdictRecord(
        claim_id=claim.claim_id,
        verdict=verdict,
        confidence=confidence,
        summary=summary,
        field_checks=best_checks,
        matching_prefetch_file=best_path.name,
        evidence_sha256=sha256,
        checks_run=total_fields,
        verified_at=now_utc,
    )
    vr.sign(get_signing_key())
    return vr
