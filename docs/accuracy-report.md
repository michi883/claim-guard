# ClaimGuard Accuracy Report

## What ClaimGuard verifies accurately

**Process execution claims against Windows Prefetch files.**

ClaimGuard uses `pyscca` (libscca-python3 v20250915) to parse `.pf` files and
checks the following fields independently of agent assertions:

| Field | Verification method |
|-------|-------------------|
| `executable_name` | Case-insensitive string match against `pyscca.file.executable_filename` |
| `prefetch_hash` | Integer comparison against `pyscca.file.prefetch_hash` (formatted as 8-char uppercase hex) |
| `run_count` | Exact integer match against `pyscca.file.run_count` |
| `last_run_utc` | `pyscca.file.get_last_run_time(0)` vs claimed timestamp, within configurable tolerance (default ±2 seconds) |

Tested against 129 `.pf` files from `base-wkstn-01-c-drive.E01` (SANS SRL-2018
hackathon evidence drop). All five demo claims produced the expected verdict.

## What ClaimGuard does NOT verify yet (Phase 2)

- **Memory artifacts** — process trees, injected code, hollow processes
  (requires Volatility 3 integration).
- **Registry** — persistence keys, installed software, user profiles.
- **Network** — connection logs, DNS, firewall events.
- **Event logs** — Windows Security/System/Application EVTX.
- **Cross-source correlation** — confirming that a prefetch-verified execution
  aligns with memory, registry, and network evidence simultaneously.

## Known limitations

### Prefetch disabled on some Windows systems
Server editions of Windows disable Prefetch by default. On such systems,
no `.pf` files exist for any process. ClaimGuard will return `CONTRADICTED`
with "No prefetch artifact found" for any execution claim — which is technically
not a contradiction, just an absence of evidence. Future versions should detect
this condition and return `INCONCLUSIVE` with a note about Prefetch policy.

### Run count resets under certain conditions
Windows resets the run count in a prefetch file when the file is deleted and
recreated (e.g., after a disk cleanup or Windows upgrade). A claim of "run_count=5"
may be contradicted even if the process ran many more times historically. Analysts
should treat run_count as a lower bound after such events.

### Ephemeral signing key means verdicts cannot be archived and re-verified
ClaimGuard's HMAC key is generated fresh at each server startup. A verdict
signed in one session cannot be validated in a later session. If long-term
verdict archiving is required, a persistent key store with appropriate access
controls would be needed. This is a deliberate V1 tradeoff (simpler, anti-replay)
rather than an oversight.

### Single last_run_time index
ClaimGuard checks `get_last_run_time(0)` — the most recent run. Windows Prefetch
stores up to 8 run timestamps. A claim about a non-most-recent timestamp cannot
currently be verified. This is V1 scope.

## Demo results — five claims against base-wkstn-01

| Claim | Expected | Observed | Correct? |
|-------|---------|---------|---------|
| SVCHOST hash=FE99AE69, run_count=47, last_run=2021-09-15T17:49:04Z | VERIFIED | VERIFIED | Yes |
| SVCHOST hash=FE99AE69, run_count=127 (hallucinated) | CONTRADICTED | CONTRADICTED (observed: 47) | Yes |
| CHROME hash=D999B1BA, last_run=2021-09-14T12:30:00Z (hallucinated) | CONTRADICTED | CONTRADICTED (observed: 2018-09-05T02:19:57) | Yes |
| PSEXEC lateral movement, never verified | REJECTED | REJECTED (no signed verdict) | Yes |
| CHROME.EXE existence only | VERIFIED | VERIFIED | Yes |

**False positives (claimed verified when actually wrong):** 0 observed in demo.
**False negatives (claimed contradicted when actually correct):** 0 observed in demo.

All five demo claims matched their expected verdict. Hallucinated values were
caught and real observed values were shown. The architectural lock on unverified
claims functioned as designed.
