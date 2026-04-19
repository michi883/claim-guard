# ClaimGuard — Development Brief

This is the single source of truth for building ClaimGuard.
Read this file in full before writing any code.

---

## 1. Context

**What this is:** ClaimGuard is an MCP server that verifies factual claims made by
AI forensic agents against raw evidence. It enforces, *architecturally*, the rule
that an agent cannot include a finding in its report unless ClaimGuard has
independently confirmed that finding against the evidence bytes.

**Why it exists:** This is a submission to the SANS "Find Evil!" hackathon
(findevil.devpost.com). The hackathon's core judging criteria include "IR Accuracy
(hallucinations caught and flagged)" and "Constraint Implementation — are guardrails
architectural or prompt-based?" ClaimGuard's answer to both: architecturally-enforced
claim verification backed by HMAC-signed verdicts.

**How it plays in the demo:** An IR agent (Claude Code, in a separate session) is
given a prefetch directory. It forms claims about process execution. Some claims are
correct, some are hallucinated. ClaimGuard re-parses the evidence from scratch and
issues signed verdicts. Only verified claims can appear in the final report.

---

## 2. Hard requirements (from hackathon rules)

- **License:** MIT or Apache 2.0, detectable at repo root
- **Public repo** with complete source and a README with setup instructions
- **Runs on SIFT Workstation** (Linux)
- **Architecture diagram** clearly showing components and trust boundaries
- **Evidence dataset documentation** — what was tested, where data came from, what
  was found
- **Accuracy report** — honest self-assessment of findings
- **Agent execution logs** — structured, timestamped, traceable
- **≤5 minute demo video** with live terminal execution and audio narration

Source for requirements: https://findevil.devpost.com/rules

---

## 3. Environment

**Host:** SIFT 2026.03.24 (Ubuntu 24.04 based), running in VirtualBox.
**User:** `sansforensics` (default SIFT user)
**venv:** `~/claimguard-venv` (created with `--system-site-packages`)
  - `pyscca` (from apt package `libscca-python3`, version `20250915`) is inherited
    from system Python — confirmed importable inside the venv
  - `mcp` and `pydantic` NOT yet installed; install with `--ignore-installed` flag
    to avoid conflicts with inherited system packages
**Evidence:** 129 prefetch `.pf` files at `/cases/wkstn01/prefetch/` (read-only;
extracted from `base-wkstn-01-c-drive.E01` from the SANS hackathon drop).
**Repo location:** `~/claimguard/` (this directory)

---

## 4. Demo scenario — anchored to real evidence

All data below is from real prefetch files on `base-wkstn-01`. These values MUST
appear verbatim in the demo script.

### Reference prefetch file 1: `SVCHOST.EXE-FE99AE69.pf`
- executable: `SVCHOST.EXE`
- prefetch_hash: `FE99AE69`
- run_count: `47`
- last_run: `2021-09-15 17:49:04.230948`

### Reference prefetch file 2: `CHROME.EXE-D999B1BA.pf`
- executable: `CHROME.EXE`
- prefetch_hash: `D999B1BA`
- run_count: `103`
- last_run[0]: `2018-09-05 02:19:57.385188`

### The five demo claims

| # | Claim | Expected Verdict | Purpose |
|---|-------|------------------|---------|
| 1 | SVCHOST hash `FE99AE69`, run_count=47, last_run=2021-09-15T17:49:04Z (±2s) | **verified** | Full-detail claim matches evidence exactly — happy path |
| 2 | SVCHOST hash `FE99AE69`, run_count=**127** | **contradicted** | Hallucinated run_count — ClaimGuard shows real value (47) |
| 3 | CHROME hash `D999B1BA`, last_run=**2021-09-14T12:30:00Z** | **contradicted** | Hallucinated timestamp — real last run was 2018-09-05, off by ~3 years |
| 4 | PSEXEC.EXE used for lateral movement — **registered but never verified** | **rejected** | Demonstrates architectural lock: unverified claims cannot enter the report |
| 5 | CHROME.EXE executed on this host (no further detail) | **verified** | Loose existence-only claim — shows claim system supports varying specificity |

Claim 4 is the most important beat for the "architectural vs prompt-based" story.
Even if the agent wants to include a claim, the report generator refuses to emit
it without a signed verdict.

---

## 5. Architecture

### Core design principle

The agent can *form* claims freely, but cannot *produce* verdicts. Verdicts are
HMAC-signed by the MCP server using a key the agent never sees (separate process).
The report generator validates signatures before including any claim in any
findings section. Unsigned claims are rejected.

### Three MCP tools (complete API surface)

```
register_claim(case_id, claim_type, evidence_path, narrative, payload) -> {claim_id, status}
verify_claim(claim_id) -> VerdictRecord (signed)
get_verified_report(case_id) -> structured report with confirmed/contradicted/inconclusive/rejected
```

### Verification is independent

`verify_claim` does NOT look at what the agent has said or done. It opens the
evidence file fresh, parses it with `pyscca`, and checks every claimed field
against ground truth. The agent's reasoning is irrelevant; only the evidence bytes
matter.

### Trust boundary

```
┌────────────────────────────────────────────────────────┐
│  Agent process (Claude Code, demo session)             │
│  - Can form claims                                     │
│  - Can call MCP tools                                  │
│  - Does NOT have signing key                           │
│  - Cannot produce verdicts                             │
└──────────────────────┬─────────────────────────────────┘
                       │ MCP stdio
                       ▼
┌────────────────────────────────────────────────────────┐
│  ClaimGuard MCP server process                         │
│  - Holds HMAC signing key (ephemeral per process)      │
│  - Re-parses evidence bytes on every verify_claim      │
│  - Signs verdicts                                      │
│  - get_verified_report rejects unsigned claims         │
└──────────────────────┬─────────────────────────────────┘
                       │ read-only
                       ▼
┌────────────────────────────────────────────────────────┐
│  Evidence: /cases/wkstn01/prefetch/*.pf                │
└────────────────────────────────────────────────────────┘
```

---

## 6. What to build

### Directory layout

```
~/claimguard/
├── LICENSE                           # MIT
├── README.md                         # architecture, setup, how to run demo
├── BRIEF.md                          # this file (source of truth)
├── CLAUDE.md                         # development contract (already exists)
├── requirements.txt                  # mcp, pydantic (pyscca inherited from system)
├── claimguard_mcp/
│   ├── __init__.py
│   ├── schema.py                     # Claim, VerdictRecord, HMAC signing
│   ├── verifier.py                   # pyscca-based prefetch verification
│   └── server.py                     # FastMCP server, three tools
├── tests/
│   ├── __init__.py
│   └── test_verifier.py              # verifies contradiction, verification, signature tampering
├── demo/
│   └── run_demo.py                   # the 5-claim scenario, runs end-to-end in-process
├── demo-assets/                      # templates for the eventual demo workspace
│   ├── CLAUDE.md.template            # behavioral contract for the IR agent
│   └── mcp.json.template             # MCP config pointing at ClaimGuard
├── docs/
│   ├── architecture.md               # written version of the trust boundary diagram
│   ├── accuracy-report.md            # honest self-assessment
│   └── evidence-dataset.md           # what was tested
└── logs/
    └── demo_execution.log            # capture of demo output for submission
```

### `claimguard_mcp/schema.py`

- `Verdict` enum: `VERIFIED | CONTRADICTED | INCONCLUSIVE`
- `Confidence` enum: `HIGH | MEDIUM | LOW`
- `ClaimType` enum: currently only `PROCESS_EXECUTION`
- `ProcessExecutionClaim` dataclass:
  - `executable_name: str` (required; e.g. "SVCHOST.EXE")
  - `prefetch_hash: str | None` (e.g. "FE99AE69") — optional for loose claims
  - `run_count: int | None` — optional
  - `last_run_utc: str | None` — ISO 8601, optional
  - `last_run_tolerance_seconds: int = 2` — default wiggle room for timestamp match
- `Claim` dataclass: case_id, claim_type, evidence_path (prefetch directory),
  narrative, payload (dict), claim_id (generated)
- `FieldCheck` dataclass: field_name, claimed_value, observed_value, matched, note
- `VerdictRecord` dataclass: claim_id, verdict, confidence, summary, field_checks,
  matching_prefetch_file (filename), evidence_sha256 (of the matched .pf file),
  checks_run, verified_at, signature
  - `sign(key: bytes)` — HMAC-SHA256 over canonical JSON (excluding signature field)
  - `verify_signature(key: bytes) -> bool` — uses `hmac.compare_digest`
- `get_signing_key()` — returns per-process ephemeral key (32 bytes from
  `os.urandom` unless `CLAIMGUARD_KEY_HEX` is set in environment)

### `claimguard_mcp/verifier.py`

Single public function:

```python
def verify_process_execution_claim(claim: Claim) -> VerdictRecord
```

Logic:

1. Resolve evidence directory from `claim.evidence_path`. If not a directory, or
   missing, return INCONCLUSIVE with note.
2. Find candidate `.pf` files by name:
   - If `prefetch_hash` is set: exact match `{EXECUTABLE}-{HASH}.pf`
   - Otherwise: all files starting with `{EXECUTABLE}-`
3. If no candidates: return CONTRADICTED with summary "no prefetch artifact for
   <EXECUTABLE> found; agent claim cannot be true."
4. For each candidate, open with pyscca and score per-field:
   - `executable_name` — always check (case-insensitive on Windows)
   - `prefetch_hash` — check if provided
   - `run_count` — check if provided (exact match)
   - `last_run_utc` — check if provided; compare against `get_last_run_time(0)`
     with `last_run_tolerance_seconds` tolerance. If the candidate file has no
     run times at all, mark as not-matched with note "no run timestamps in pf".
5. Pick the best-scoring candidate. Decision rules:
   - All fields match → VERIFIED (HIGH)
   - `executable_name` matches but `prefetch_hash` claimed and doesn't match →
     CONTRADICTED (HIGH) — "claim specifies hash X; no such file"
   - `executable_name` + `prefetch_hash` match but `run_count`/`last_run_utc`
     wrong → CONTRADICTED (HIGH) — per-field evidence in field_checks
   - Only `executable_name` claimed (loose claim) and at least one candidate exists
     → VERIFIED (HIGH or MEDIUM depending on candidate count)
6. Always populate `evidence_sha256` with SHA-256 of the matched `.pf` file (for
   traceability — hackathon requires "findings traceable to specific artifacts").

### `claimguard_mcp/server.py`

```python
from mcp.server.fastmcp import FastMCP
```

(Not `from fastmcp import FastMCP`. We use the version bundled with the `mcp`
package from PyPI. This avoids depending on the standalone FastMCP package
versioning.)

Three tools, each with clear docstrings (docstrings become tool descriptions in
the MCP schema):

- `register_claim(case_id, claim_type, evidence_path, narrative, payload)` —
  validates payload shape, stores claim in memory, returns claim_id with note
  "Call verify_claim next."
- `verify_claim(claim_id)` — fetches the claim, runs the verifier, signs the
  verdict with the per-process key, stores it, returns the dict form.
- `get_verified_report(case_id)` — iterates registered claims for the case,
  validates each verdict's signature, sorts into confirmed / contradicted /
  inconclusive / rejected.

Logging goes to stderr (STDIO transport requires stdout stay clean for JSON-RPC).

Entry point runs `mcp.run(transport="stdio")`.

### `demo/run_demo.py`

Runs the five-claim scenario IN-PROCESS (direct imports, no MCP transport). This
is for the development smoke test and the hackathon's required execution log.
The eventual screencast demo uses the MCP server properly with Claude Code as
the agent — that's a separate workspace (see `demo-assets/` below).

Output should be human-readable, showing each claim's registration, verification,
and the final report. Save the full output to `logs/demo_execution.log` when run
with a `--log` flag.

### `tests/test_verifier.py`

Minimum three tests:
1. `test_verified_claim_matches_real_prefetch` — uses `SVCHOST.EXE-FE99AE69.pf`
   from `/cases/wkstn01/prefetch/`, asserts VERIFIED with correct run_count.
2. `test_contradicted_claim_wrong_run_count` — asserts CONTRADICTED and that
   field_checks shows the correct observed value.
3. `test_signature_tampering_rejected` — creates a verdict, tampers with its
   `summary` after signing, asserts `verify_signature` returns False.

Use `pytest`. Skip tests cleanly if `/cases/wkstn01/prefetch/` isn't present
(so the repo can be installed on systems without the evidence).

### `demo-assets/CLAUDE.md.template`

This is a deliverable, not a development artifact. It will be copied into the
eventual demo workspace (e.g., `/cases/wkstn01/claimguard-demo/CLAUDE.md`).
Content: behavioral contract for the IR agent. Short and focused:

- Role: IR agent investigating base-wkstn-01
- Rule: every claim MUST be registered, verified, and appear in the
  `get_verified_report` output before being included in your report prose
- Tool list: `register_claim`, `verify_claim`, `get_verified_report`
- Note: the architecture enforces this regardless of prompt — the report
  generator refuses unsigned claims

### `demo-assets/mcp.json.template`

Claude Code MCP config pointing at the ClaimGuard server. Something like:

```json
{
  "mcpServers": {
    "claimguard": {
      "command": "/home/sansforensics/claimguard-venv/bin/python",
      "args": ["-m", "claimguard_mcp.server"],
      "env": {
        "PYTHONPATH": "/home/sansforensics/claimguard"
      }
    }
  }
}
```

### `README.md`

Sections in order:

1. **What is ClaimGuard** — one paragraph, plain English
2. **The architectural claim** — the prompt-vs-architectural story in 3 bullets
3. **Architecture diagram** — ASCII block diagram from section 5 of this brief
4. **Prerequisites** — SIFT workstation, pyscca (apt package), Python 3.10+
5. **Setup** — clone, venv with `--system-site-packages`,
   `pip install --ignore-installed -r requirements.txt`
6. **Running the demo** — two paths:
   - Fast smoke test: `python demo/run_demo.py` (in-process, no MCP transport)
   - Full MCP demo: copy `demo-assets/` into a demo workspace, configure
     Claude Code, prompt the agent to investigate
7. **The claim types** — ProcessExecutionClaim shape and what each field does
8. **Evidence this was tested against** — base-wkstn-01 from SRL-2018, 129 `.pf`
   files, link to SANS hackathon drop
9. **Accuracy report** — link to `docs/accuracy-report.md`
10. **What's next (Phase 2)** — memory cross-source verification, additional
    claim types, persistent signing keys

### `docs/architecture.md`

Detailed version of the trust boundary diagram. Explains:
- Why HMAC over per-process random key (and the tradeoff: verdicts don't survive
  server restart — which is an intentional anti-replay property)
- What the agent CAN do (form claims, see verdict outcomes)
- What the agent CANNOT do (forge signatures, bypass the report generator, write
  findings without routing through ClaimGuard)
- Where the system trusts the MCP transport (integrity of the stdio channel from
  Claude Code to the server process; this is outside ClaimGuard's scope)

### `docs/accuracy-report.md`

Honest self-assessment. Sections:
- What ClaimGuard verifies accurately (process execution claims against prefetch)
- What it doesn't verify yet (memory, registry, network — Phase 2)
- Known limitations:
  - Prefetch disabled on some Windows systems → loose claims can't be ruled out
  - Run count in prefetch resets under certain conditions (upgrades, file deletion)
  - Ephemeral signing key means verdicts can't be archived and re-verified later
- False positives found during testing (if any)
- False negatives found during testing (if any)

### `docs/evidence-dataset.md`

- Source: SANS Find Evil! hackathon evidence drop, SRL-2018 Compromised APT
  Attack Scenarios folder
- Specific file: `base-wkstn-01-c-drive.E01`
- Mount procedure: `ewfmount` → `ntfs-3g` with `uid=1000,gid=1000,ro`
  (volume image, no partition table offset needed)
- Prefetch extracted: 129 `.pf` files
- Activity time range: 2018-2021 based on observed `last_run` timestamps
- Host profile: Windows 10 consumer workstation, McAfee AV, Chrome stopped in
  September 2018, other services continued to 2021

---

## 7. Build order (recommended)

1. `requirements.txt` + `LICENSE` + `claimguard_mcp/__init__.py` — skeleton
2. `claimguard_mcp/schema.py` — types first, everything builds on them
3. `claimguard_mcp/verifier.py` — the hard part; test interactively against
   `/cases/wkstn01/prefetch/SVCHOST.EXE-FE99AE69.pf` to verify pyscca API usage
4. `tests/test_verifier.py` — lock in the verifier with tests before moving on
5. `claimguard_mcp/server.py` — thin wrapper over verifier
6. `demo/run_demo.py` — the 5-claim scenario; this is the smoke test
7. Run the demo; capture output to `logs/demo_execution.log`
8. `README.md`, `docs/*.md`, `demo-assets/*.template`
9. Git init, commit, write a clear commit history

---

## 8. Definition of done

A judge clones the repo on a fresh SIFT VM, follows the README, and:

1. The venv installs without errors
2. `pytest` passes (with evidence path configurable or skipped if missing)
3. `python demo/run_demo.py` runs end-to-end and prints a report showing:
   - 2 verified claims (SVCHOST full-detail, CHROME existence)
   - 2 contradicted claims (wrong run_count, wrong timestamp) with real observed
     values shown
   - 1 rejected claim (PSEXEC, never verified)
4. `demo-assets/CLAUDE.md.template` is a complete, copy-pasteable behavioral
   contract
5. README's architecture diagram and the prompt-vs-architectural story are
   immediately understandable

---

## 9. Things NOT to do

- Don't add a CLI. The MCP server IS the product.
- Don't add more claim types beyond `ProcessExecutionClaim`. V1 depth beats V2
  breadth for hackathon judging.
- Don't persist signing keys. Ephemeral per-process keys are intentional.
- Don't write to `/cases/wkstn01/prefetch/`. It's evidence; read-only.
- Don't use `uv` or `poetry`. Judges will follow the README with plain
  `python3 -m venv` and `pip install`. Keep it standard.
- Don't introduce memory analysis or Volatility. That's Phase 2.
- Don't check in the `.pf` files. They're evidence, not code; they belong in
  `/cases/`, referenced from README.
- Don't exceed the scope above. If uncertain, ship the minimum that demonstrates
  the architectural claim.

---

## 10. Operating notes for the build session

- You have full write access to `~/claimguard/` and its subdirectories.
- You have read-only access to `/cases/wkstn01/prefetch/` for tests and demos.
- Do NOT write to `/cases/`, `/mnt/`, or `/media/` (evidence directories).
- Use the venv at `~/claimguard-venv`. Activate with
  `source ~/claimguard-venv/bin/activate`.
- `pyscca` is already installed system-wide and visible through the venv;
  verify with `python -c "import pyscca; print(pyscca.get_version())"`.
- When installing `mcp` and `pydantic`, use `--ignore-installed` to avoid
  conflicts with inherited system packages.
- Log to stderr in the MCP server (STDIO transport requires stdout stay clean
  for JSON-RPC).
- Timestamps in UTC throughout.

When done, print the full demo output so the operator can review it.
