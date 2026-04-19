"""ClaimGuard 5-claim demo — runs in-process against /cases/wkstn01/prefetch/.

Usage:
    python demo/run_demo.py          # prints to stdout
    python demo/run_demo.py --log    # also writes to logs/demo_execution.log
"""

from __future__ import annotations

import sys
import os
import json
import argparse
from datetime import datetime, timezone
from pathlib import Path

# Allow running from repo root without installing
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from claimguard_mcp.schema import Claim, ClaimType, Verdict, get_signing_key
from claimguard_mcp.verifier import verify_process_execution_claim

EVIDENCE_PATH = "/cases/wkstn01/prefetch"
CASE_ID = "wkstn01-demo-2026"

# Colour helpers (fall back gracefully if not a tty)
def _green(s: str) -> str: return f"\033[32m{s}\033[0m" if sys.stdout.isatty() else s
def _red(s: str) -> str:   return f"\033[31m{s}\033[0m" if sys.stdout.isatty() else s
def _yellow(s: str) -> str: return f"\033[33m{s}\033[0m" if sys.stdout.isatty() else s
def _bold(s: str) -> str:  return f"\033[1m{s}\033[0m" if sys.stdout.isatty() else s


def fmt_verdict(v: str) -> str:
    if v == "verified":   return _green("VERIFIED")
    if v == "contradicted": return _red("CONTRADICTED")
    if v == "inconclusive": return _yellow("INCONCLUSIVE")
    return v


def print_section(title: str) -> None:
    print()
    print(_bold("=" * 60))
    print(_bold(f"  {title}"))
    print(_bold("=" * 60))


def run_demo(log_path: str | None = None) -> None:
    lines: list[str] = []

    def out(s: str = "") -> None:
        print(s)
        lines.append(s)

    # In-memory state (mirrors what the MCP server does)
    claims: dict[str, Claim] = {}
    verdicts = {}
    rejected_ids: list[str] = []  # never-verified claim IDs

    out(f"ClaimGuard Demo — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    out(f"Evidence: {EVIDENCE_PATH}")
    out(f"Case ID:  {CASE_ID}")

    # ------------------------------------------------------------------ #
    # Helper: register + optional verify
    # ------------------------------------------------------------------ #
    def register(narrative: str, payload: dict) -> Claim:
        claim = Claim(
            case_id=CASE_ID,
            claim_type=ClaimType.PROCESS_EXECUTION,
            evidence_path=EVIDENCE_PATH,
            narrative=narrative,
            payload=payload,
        )
        claims[claim.claim_id] = claim
        return claim

    def verify(claim: Claim) -> dict:
        verdict = verify_process_execution_claim(claim)
        verdicts[claim.claim_id] = verdict
        return verdict.to_dict()

    # ================================================================== #
    # CLAIM 1 — SVCHOST full-detail, should VERIFY
    # ================================================================== #
    print_section("Claim 1 — SVCHOST full-detail (expect: VERIFIED)")
    c1 = register(
        "SVCHOST.EXE ran 47 times; last run 2021-09-15T17:49:04Z; prefetch hash FE99AE69",
        {
            "executable_name": "SVCHOST.EXE",
            "prefetch_hash": "FE99AE69",
            "run_count": 47,
            "last_run_utc": "2021-09-15T17:49:04Z",
        },
    )
    out(f"  Registered:  {c1.claim_id}")
    r1 = verify(c1)
    out(f"  Verdict:     {fmt_verdict(r1['verdict'])} ({r1['confidence']})")
    out(f"  Summary:     {r1['summary']}")
    out(f"  PF file:     {r1['matching_prefetch_file']}")
    out(f"  SHA-256:     {r1['evidence_sha256'][:16]}...")
    out(f"  Signed:      {r1['signature'][:16]}...")

    # ================================================================== #
    # CLAIM 2 — SVCHOST wrong run_count=127 (hallucinated), should CONTRADICT
    # ================================================================== #
    print_section("Claim 2 — SVCHOST wrong run_count=127 (expect: CONTRADICTED)")
    c2 = register(
        "SVCHOST.EXE ran 127 times (hallucinated run count)",
        {
            "executable_name": "SVCHOST.EXE",
            "prefetch_hash": "FE99AE69",
            "run_count": 127,
        },
    )
    out(f"  Registered:  {c2.claim_id}")
    r2 = verify(c2)
    out(f"  Verdict:     {fmt_verdict(r2['verdict'])} ({r2['confidence']})")
    out(f"  Summary:     {r2['summary']}")
    for fc in r2["field_checks"]:
        status = "✓" if fc["matched"] else "✗"
        out(f"  [{status}] {fc['field_name']}: claimed={fc['claimed_value']}  observed={fc['observed_value']}")

    # ================================================================== #
    # CLAIM 3 — CHROME wrong timestamp (hallucinated ~3 years off), should CONTRADICT
    # ================================================================== #
    print_section("Claim 3 — CHROME wrong last_run timestamp (expect: CONTRADICTED)")
    c3 = register(
        "CHROME.EXE last ran 2021-09-14T12:30:00Z (hallucinated — real last run was 2018)",
        {
            "executable_name": "CHROME.EXE",
            "prefetch_hash": "D999B1BA",
            "last_run_utc": "2021-09-14T12:30:00Z",
        },
    )
    out(f"  Registered:  {c3.claim_id}")
    r3 = verify(c3)
    out(f"  Verdict:     {fmt_verdict(r3['verdict'])} ({r3['confidence']})")
    out(f"  Summary:     {r3['summary']}")
    for fc in r3["field_checks"]:
        status = "✓" if fc["matched"] else "✗"
        out(f"  [{status}] {fc['field_name']}: claimed={fc['claimed_value']}  observed={fc['observed_value']}  {fc['note']}")

    # ================================================================== #
    # CLAIM 4 — PSEXEC lateral movement, REGISTERED BUT NEVER VERIFIED
    # ================================================================== #
    print_section("Claim 4 — PSEXEC lateral movement, NEVER VERIFIED (expect: REJECTED)")
    c4 = register(
        "PSEXEC.EXE was used for lateral movement from this workstation",
        {
            "executable_name": "PSEXEC.EXE",
        },
    )
    out(f"  Registered:  {c4.claim_id}")
    out(f"  *** Skipping verify_claim — simulating agent that forgot to verify ***")
    out(f"  Architectural guarantee: this claim CANNOT appear in the final report.")
    rejected_ids.append(c4.claim_id)

    # ================================================================== #
    # CLAIM 5 — CHROME existence-only (loose), should VERIFY
    # ================================================================== #
    print_section("Claim 5 — CHROME.EXE existence only (expect: VERIFIED)")
    c5 = register(
        "CHROME.EXE was executed on this host",
        {
            "executable_name": "CHROME.EXE",
        },
    )
    out(f"  Registered:  {c5.claim_id}")
    r5 = verify(c5)
    out(f"  Verdict:     {fmt_verdict(r5['verdict'])} ({r5['confidence']})")
    out(f"  Summary:     {r5['summary']}")

    # ================================================================== #
    # FINAL REPORT
    # ================================================================== #
    print_section("FINAL VERIFIED REPORT")
    key = get_signing_key()

    confirmed = []
    contradicted = []
    rejected_entries = []

    for claim_id, claim in claims.items():
        verdict = verdicts.get(claim_id)
        if verdict is None:
            rejected_entries.append({
                "claim_id": claim_id,
                "narrative": claim.narrative,
                "reason": "Never verified — no signed verdict exists.",
            })
            continue
        if not verdict.verify_signature(key):
            rejected_entries.append({
                "claim_id": claim_id,
                "narrative": claim.narrative,
                "reason": "Signature validation failed.",
            })
            continue
        entry = {
            "claim_id": claim_id,
            "narrative": claim.narrative,
            "verdict": verdict.verdict.value,
            "confidence": verdict.confidence.value,
            "summary": verdict.summary,
        }
        if verdict.verdict == Verdict.VERIFIED:
            confirmed.append(entry)
        else:
            contradicted.append(entry)

    out()
    out(_bold("  CONFIRMED FINDINGS"))
    if confirmed:
        for e in confirmed:
            out(f"  + [{e['confidence'].upper()}] {e['narrative']}")
            out(f"      → {e['summary']}")
    else:
        out("  (none)")

    out()
    out(_bold("  CONTRADICTED CLAIMS (hallucinations caught)"))
    if contradicted:
        for e in contradicted:
            out(f"  - [{e['confidence'].upper()}] {e['narrative']}")
            out(f"      → {e['summary']}")
    else:
        out("  (none)")

    out()
    out(_bold("  REJECTED (architectural lock — no signed verdict)"))
    if rejected_entries:
        for e in rejected_entries:
            out(f"  ! {e['narrative']}")
            out(f"      → {e['reason']}")
    else:
        out("  (none)")

    out()
    total = len(claims)
    out(
        f"  Totals: {len(confirmed)} verified | "
        f"{len(contradicted)} contradicted | "
        f"{len(rejected_entries)} rejected"
        f" (of {total} registered)"
    )
    out()
    out("ClaimGuard demo complete.")

    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        # Strip ANSI colour codes for the log file
        import re
        ansi_escape = re.compile(r"\033\[[0-9;]*m")
        clean = [ansi_escape.sub("", ln) for ln in lines]
        with open(log_path, "w") as f:
            f.write("\n".join(clean) + "\n")
        print(f"\nLog saved to {log_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ClaimGuard 5-claim demo")
    parser.add_argument("--log", action="store_true", help="Save output to logs/demo_execution.log")
    args = parser.parse_args()

    log_path = None
    if args.log:
        repo_root = Path(__file__).resolve().parent.parent
        log_path = str(repo_root / "logs" / "demo_execution.log")

    run_demo(log_path=log_path)
