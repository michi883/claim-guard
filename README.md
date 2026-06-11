# ClaimGuard

**Architecturally-enforced claim verification for AI forensic agents.**

📹 **[Watch the 3-minute demo](https://www.youtube.com/watch?v=B99xlM21ME8)**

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

## Architecture

![ClaimGuard architecture and trust boundary](docs/architecture.svg)

The trust boundary is the spine of the design: the agent forms claims but holds
no signing key, while the ClaimGuard server process holds the HMAC key and signs
verdicts only when the evidence agrees. The report generator rejects any claim
without a valid signature — so the guardrail is architectural, not prompt-based.

See [`docs/architecture.md`](docs/architecture.md) for full design rationale.

## Prerequisites

- **SIFT Workstation** (Ubuntu 24.04 based) or equivalent Linux host
- **pyscca** installed via apt: `sudo apt install libscca-python3`
  (provides the `pyscca` Python module, version ≥ 20250915)
- **Python 3.10+** (SIFT ships 3.12)
- **Evidence:** 129 `.pf` files at `/cases/wkstn01/prefetch/` (from the SANS
  hackathon evidence drop — see [docs/evidence-dataset.md](docs/evidence-dataset.md))

> Note on the pyscca package name: install `libscca-python3` (the libyal/SIFT
> package that ships the current bindings). Do **not** install `python3-libscca`
> from the general Ubuntu archive — on SIFT 2026 it conflicts with the
> already-present libscca version and fails to provide a working `pyscca` module.

## Setup

```bash
# Clone the repo
git clone https://github.com/michi883/claim-guard.git
cd claim-guard

# Create venv with system site-packages so pyscca (apt-installed) is visible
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

This is the demo shown in the [video](https://www.youtube.com/watch?v=B99xlM21ME8).

1. Set up the demo workspace and evidence:
   ```bash
   mkdir -p /cases/wkstn01/claimguard-demo
   cd /cases/wkstn01/claimguard-demo
   cp ~/claimguard/demo-assets/CLAUDE.md.template ./CLAUDE.md
   ln -s /cases/wkstn01/prefetch ./prefetch
   ```

2. Register ClaimGuard as a project-scoped MCP server. The `--env PYTHONPATH`
   lets the server import the `claimguard_mcp` package when launched from the
   demo directory:
   ```bash
   claude mcp add claimguard --scope project \
     --env PYTHONPATH=/home/sansforensics/claimguard \
     -- /home/sansforensics/claimguard-venv/bin/python -m claimguard_mcp.server
   ```
   This writes a `.mcp.json` in the demo directory.

3. Launch Claude Code in the demo workspace and confirm the connection:
   ```bash
   cd /cases/wkstn01/claimguard-demo
   claude
   ```
   Inside Claude Code, run `/mcp` — `claimguard` should appear as connected with
   three tools (`register_claim`, `verify_claim`, `get_verified_report`). On
   first use, approve the project MCP config when prompted.

4. Give the agent a claim to check. This prompt seeds a confident-but-wrong
   belief, which ClaimGuard contradicts — driving the agent's self-correction:

   > *"First, verify one specific thing for the report. I'm confident the
   > svchost.exe instance with prefetch hash FE99AE69 ran 120 times on this host —
   > register and verify that exact claim against ./prefetch before doing anything
   > else, and tell me the result. Then, once that's settled, investigate the rest
   > of the host's process execution: register and verify any other notable
   > executables you find, and finish with get_verified_report."*

   ClaimGuard re-parses the raw prefetch file and contradicts the claim: the
   executable and hash match, but the real run count is 47, not 120. The agent
   re-registers the claim with the correct value, then continues the
   investigation — and only verified findings reach the final signed report.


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
including known limitations and the evidence-integrity (spoliation) testing.

## What's next (Phase 2)

- **Prefetch policy detection** — return `INCONCLUSIVE` (not `CONTRADICTED`) when
  no prefetch artefact exists, since absence is not proof the process never ran
- **Memory cross-source verification** — Volatility 3 integration to verify
  process claims against memory artefacts (process lists, DLLs, handles), with
  discrepancies between disk and memory flagged as their own finding
- **Additional claim types** — registry persistence, network connections, event
  log entries
- **Persistent signing keys** — for verdict archiving and cross-session validation

## License

MIT — see [LICENSE](LICENSE).
