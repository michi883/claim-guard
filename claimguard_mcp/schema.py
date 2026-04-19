"""Schema types, HMAC signing, and signing key management for ClaimGuard."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


# --- Signing key ----------------------------------------------------------------

_PROCESS_KEY: bytes | None = None


def get_signing_key() -> bytes:
    """Return the per-process ephemeral HMAC key.

    Uses CLAIMGUARD_KEY_HEX env var if set (for reproducible testing),
    otherwise generates 32 random bytes once per process lifetime.
    """
    global _PROCESS_KEY
    if _PROCESS_KEY is None:
        key_hex = os.environ.get("CLAIMGUARD_KEY_HEX")
        if key_hex:
            _PROCESS_KEY = bytes.fromhex(key_hex)
        else:
            _PROCESS_KEY = os.urandom(32)
    return _PROCESS_KEY


# --- Enums ----------------------------------------------------------------------


class Verdict(str, Enum):
    VERIFIED = "verified"
    CONTRADICTED = "contradicted"
    INCONCLUSIVE = "inconclusive"


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ClaimType(str, Enum):
    PROCESS_EXECUTION = "process_execution"


# --- Claim payload --------------------------------------------------------------


@dataclass
class ProcessExecutionClaim:
    executable_name: str
    prefetch_hash: str | None = None
    run_count: int | None = None
    last_run_utc: str | None = None
    last_run_tolerance_seconds: int = 2

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ProcessExecutionClaim":
        return cls(
            executable_name=d["executable_name"],
            prefetch_hash=d.get("prefetch_hash"),
            run_count=d.get("run_count"),
            last_run_utc=d.get("last_run_utc"),
            last_run_tolerance_seconds=int(d.get("last_run_tolerance_seconds", 2)),
        )


# --- Core claim -----------------------------------------------------------------


@dataclass
class Claim:
    case_id: str
    claim_type: ClaimType
    evidence_path: str
    narrative: str
    payload: dict[str, Any]
    claim_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def created_at_utc(self) -> str:
        return datetime.now(timezone.utc).isoformat()


# --- Field-level check ----------------------------------------------------------


@dataclass
class FieldCheck:
    field_name: str
    claimed_value: Any
    observed_value: Any
    matched: bool
    note: str = ""


# --- Verdict record -------------------------------------------------------------


@dataclass
class VerdictRecord:
    claim_id: str
    verdict: Verdict
    confidence: Confidence
    summary: str
    field_checks: list[FieldCheck]
    matching_prefetch_file: str
    evidence_sha256: str
    checks_run: int
    verified_at: str
    signature: str = ""

    def _canonical_json(self) -> bytes:
        """Stable JSON blob over all fields except signature."""
        doc = {
            "claim_id": self.claim_id,
            "verdict": self.verdict.value,
            "confidence": self.confidence.value,
            "summary": self.summary,
            "field_checks": [
                {
                    "field_name": fc.field_name,
                    "claimed_value": fc.claimed_value,
                    "observed_value": fc.observed_value,
                    "matched": fc.matched,
                    "note": fc.note,
                }
                for fc in self.field_checks
            ],
            "matching_prefetch_file": self.matching_prefetch_file,
            "evidence_sha256": self.evidence_sha256,
            "checks_run": self.checks_run,
            "verified_at": self.verified_at,
        }
        return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()

    def sign(self, key: bytes) -> None:
        """Compute and store HMAC-SHA256 over canonical JSON."""
        self.signature = hmac.new(key, self._canonical_json(), hashlib.sha256).hexdigest()

    def verify_signature(self, key: bytes) -> bool:
        """Return True iff the stored signature is valid for the given key."""
        expected = hmac.new(key, self._canonical_json(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(self.signature, expected)

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "verdict": self.verdict.value,
            "confidence": self.confidence.value,
            "summary": self.summary,
            "field_checks": [
                {
                    "field_name": fc.field_name,
                    "claimed_value": fc.claimed_value,
                    "observed_value": fc.observed_value,
                    "matched": fc.matched,
                    "note": fc.note,
                }
                for fc in self.field_checks
            ],
            "matching_prefetch_file": self.matching_prefetch_file,
            "evidence_sha256": self.evidence_sha256,
            "checks_run": self.checks_run,
            "verified_at": self.verified_at,
            "signature": self.signature,
        }
