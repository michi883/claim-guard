# ClaimGuard

**Architecturally-enforced claim verification for AI forensic agents.**

## What is ClaimGuard

ClaimGuard is an MCP server that sits between an AI forensic agent and raw
evidence. When the agent forms a factual claim — "SVCHOST.EXE ran 47 times,
last seen 2021-09-15" — ClaimGuard independently re-parses the evidence bytes
and checks every claimed field against ground truth. Verified claims receive an
HMAC-signed verdict. Only signed verdicts can appear in the final report.

## The architectural claim

- **Prompt-based guardrails can be overridden.** An agent that "promises not to
  hallucinate" can still emit wrong findings. The promise is in the context
  window, not in the system.
- **ClaimGuard's guardrail is in the system.** The signing key lives only in the
  ClaimGuard server process. The agent cannot forge a signature. The report
  generator validates signatures before including any claim in findings.
- **Unverified claims cannot enter the report regardless of what the agent
  asserts.** If the agent skips `verify_claim`, the claim lands in `rejected` —
  no prose, no findings, no exception.

## Architecture diagram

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

See [`docs/architecture.md`](docs/architecture.md) for full design rationale.

## Prerequisites

- **SIFT Workstation** (Ubuntu 24.04 based) or equivalent Linux host
- **pyscca** installed via apt: `sudo apt install python3-libscca` (package:
  `libscca-python3`, version ≥ 20250915)
- **Python 3.10+** (SIFT ships 3.12)
- **Evidence:** 129 `.pf` files at `/cases/wkstn01/prefetch/` (from the SANS
  hackathon evidence drop — see [docs/evidence-dataset.md](docs/evidence-dataset.md))

## Setup

```bash
# Clone the repo
git clone https://github.com/YOUR_ORG/claimguard.git
cd claimguard

# Create venv with system site-packages so pyscca is visible
python3 -m venv --system-site-packages ~/claimguard-venv
source ~/claimguard-venv/bin/activate

# Install dependencies (--ignore-installed avoids conflicts with system packages)
pip install --ignore-installed -r requirements.txt

# Verify pyscca is importable
python3 -c "import pyscca; print('pyscca', pyscca.get_version())"
```

## Running the demo

### Fast smoke test (in-process, no MCP transport)

```bash
source ~/claimguard-venv/bin/activate
python demo/run_demo.py
```

With log capture:

```bash
python demo/run_demo.py --log
# Output saved to logs/demo_execution.log
```

### Full MCP demo (Claude Code as the agent)

1. Copy the demo workspace templates:
   ```bash
   mkdir -p /cases/wkstn01/claimguard-demo
   cp demo-assets/CLAUDE.md.template /cases/wkstn01/claimguard-demo/CLAUDE.md
   cp demo-assets/mcp.json.template /cases/wkstn01/claimguard-demo/mcp.json
   ln -s /cases/wkstn01/prefetch /cases/wkstn01/claimguard-demo/prefetch
   ```
2. Open Claude Code in the demo workspace:
   ```bash
   cd /cases/wkstn01/claimguard-demo
   claude --mcp-config mcp.json
   ```
3. Prompt the agent: *"Investigate process execution on this host. Register and
   verify claims for anything interesting you find in the prefetch directory.
   Then call get_verified_report and present the results."*

## Running tests

```bash
source ~/claimguard-venv/bin/activate
pytest -v
```

Tests that require evidence at `/cases/wkstn01/prefetch/` skip automatically if
the path is absent (for judges running on systems without the evidence drop).

## The claim types

### `ProcessExecutionClaim`

| Field | Type | Required | Description |
|-------|------|---------|-------------|
| `executable_name` | `str` | Yes | Name of the executable (e.g. `SVCHOST.EXE`) |
| `prefetch_hash` | `str \| None` | No | 8-char hex hash from the `.pf` filename |
| `run_count` | `int \| None` | No | Number of times the process ran |
| `last_run_utc` | `str \| None` | No | Most recent run time, ISO 8601 UTC |
| `last_run_tolerance_seconds` | `int` | No | Timestamp match tolerance (default: 2) |

Omit optional fields for loose existence claims. A claim of just
`{"executable_name": "CHROME.EXE"}` verifies that Chrome ran on this host.
A fully-detailed claim verifies every field independently.

## Evidence this was tested against

Source: SANS Find Evil! hackathon evidence drop, SRL-2018 Compromised APT
Attack Scenarios — `base-wkstn-01-c-drive.E01`.

129 Windows Prefetch files covering activity from 2018 (Chrome's last run)
through September 2021. Host profile: Windows 10 consumer workstation with
McAfee AV.

See [docs/evidence-dataset.md](docs/evidence-dataset.md) for mount procedure
and reference artefacts.

## Accuracy report

See [docs/accuracy-report.md](docs/accuracy-report.md) for a full self-assessment
including known limitations.

## What's next (Phase 2)

- **Memory cross-source verification** — Volatility 3 integration to verify
  process claims against memory artefacts (process lists, DLLs, handles)
- **Additional claim types** — registry persistence, network connections, event
  log entries
- **Persistent signing keys** — for verdict archiving and cross-session validation
- **Prefetch policy detection** — return INCONCLUSIVE (not CONTRADICTED) when
  Prefetch is disabled on the target system

## License

MIT — see [LICENSE](LICENSE).
