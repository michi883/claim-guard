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
hackathon evidence drop).

---

## Evidence integrity (spoliation) — tested

ClaimGuard's central forensic claim is that verification is **non-destructive**:
analyzing evidence to confirm or contradict a claim never alters the evidence.
We verify this three ways — source inspection, empirical hashing, and acquisition
controls — rather than asserting it.

### 1. Architectural: no write path exists in code

The verification layer contains exactly **one** evidence-file operation, a
read-only open for hashing:

```
claimguard_mcp/verifier.py:27:    with open(path, "rb") as f:
```

A source-wide search for write modes, deletions, and mutation calls
(`'w'`, `'a'`, `wb`, `w+`, `os.remove`, `os.unlink`, `shutil`, `.write()`)
across `claimguard_mcp/` returns **zero matches**. Prefetch parsing is delegated
to `pyscca`, which opens files read-only. ClaimGuard therefore has no code path
capable of modifying an evidence file — this is an architectural property, not a
runtime restriction or a prompt instruction.

### 2. Empirical: byte-identical before and after a full run

We hashed all 129 evidence files (SHA-256), ran a complete verification pass over
the evidence (the 5-claim demo, which reads every referenced `.pf`), and re-hashed:

```
sha256sum *.pf > before.sha256
python demo/run_demo.py
sha256sum *.pf > after.sha256
diff before.sha256 after.sha256   # → empty: all 129 files identical
```

Result: **all 129 files byte-for-byte identical** after the run. Verification
modified nothing.

### 3. Acquisition: read-only mount chain

The source disk image was mounted read-only throughout extraction, using a mount
chain that rejects writes at the OS layer:

```
ewfmount base-wkstn-01-c-drive.E01 /mnt/ewf/
ntfs-3g -o ro,show_sys_files,streams_interface=windows,uid=1000,gid=1000 \
        /mnt/ewf/ewf1 /mnt/wkstn01
```

The `ro` flag causes the kernel to reject any write to the mounted volume
(`touch` against the mount returns `Read-only file system`). Prefetch artifacts
were copied out of this read-only mount into the working evidence directory; the
original image was never writable.

### Boundary of the guarantee (honest scope)

ClaimGuard guarantees that **its own verification** is non-destructive and that
**every finding in a report is backed by a signed verdict over real evidence**.
It does **not** sandbox the broader agent: ClaimGuard does not and cannot prevent
the agent from invoking *other* tools that might write to the filesystem. The
read-only acquisition mount is the backstop for that broader concern, not
ClaimGuard itself.

This distinction matters for the hackathon's "architectural vs prompt-based
guardrails" criterion. ClaimGuard's guarantee is architectural and narrow:
*no finding without verified evidence, and verification never mutates evidence.*
It does not claim to be a full agent sandbox, and we do not want a judge to infer
that it is.

---

## Failure modes found (documented, not hidden)

The hackathon brief asks us to document failure modes we found. We found one
correctness issue and several scope limitations.

### Failure mode: "Prefetch absent" is reported as CONTRADICTED, not INCONCLUSIVE

When no `.pf` file exists for a claimed executable, ClaimGuard currently returns
`CONTRADICTED` ("no prefetch artifact found"). This is **logically incorrect**:
absence of a prefetch artifact is not proof that the process never ran. Prefetch
can be disabled (Windows Server defaults, SSD-tuning policies, group policy), or
the artifact can have been deleted. The correct verdict in these cases is
`INCONCLUSIVE` with a note about Prefetch policy, reserving `CONTRADICTED` for
cases where the artifact exists but the claimed fields disagree.

**Impact:** On a system with Prefetch disabled, every execution claim would be
wrongly marked contradicted. For `base-wkstn-01` (Prefetch enabled, 129 artifacts
present) this did not affect results, but it is a real correctness bug that a
Server-edition target would expose. **Fix is scoped for the next iteration**:
distinguish "artifact absent" (INCONCLUSIVE) from "artifact present, fields
mismatch" (CONTRADICTED).

### Scope limitation: only the most-recent run timestamp is checked

ClaimGuard checks `get_last_run_time(0)` — the most recent of up to 8 timestamps
Windows Prefetch stores. A claim about a non-most-recent execution time cannot
currently be verified. V1 scope.

### Scope limitation: run_count resets are not accounted for

Windows resets a prefetch file's run count when the file is deleted and recreated
(disk cleanup, OS upgrade). A truthful claim of "ran many times" can be
contradicted if the count was reset. Analysts should treat `run_count` as a lower
bound. ClaimGuard does not currently detect reset conditions.

### Scope limitation: ephemeral signing key

The HMAC key is generated fresh at each server start, so a verdict signed in one
session cannot be validated in a later session. This is a deliberate V1 tradeoff
(simpler, and provides anti-replay between sessions) rather than an oversight.
Long-term verdict archiving would require a persistent, access-controlled key
store.

---

## What ClaimGuard does NOT verify yet (Phase 2)

- **Memory artifacts** — process trees, injected code, hollowed processes
  (requires Volatility 3 integration). The schema and signing layer are already
  source-agnostic, so a memory verifier slots in alongside the prefetch verifier.
- **Registry** — persistence keys, installed software, user profiles.
- **Network** — connection logs, DNS, firewall events.
- **Event logs** — Windows Security/System/Application EVTX.
- **Cross-source correlation** — confirming a prefetch-verified execution aligns
  with memory, registry, and network evidence simultaneously. This is the
  highest-value Phase 2 direction: the same claim verified against two
  independent sources, with discrepancies flagged.

---

## Measured accuracy

**Scope of measurement.** The five demo claims below are a *designed
demonstration*, not a statistical accuracy sample. They were constructed to
exercise each verdict path (verified, contradicted, rejected) against known
ground truth. They demonstrate correct behavior on representative cases; they do
not constitute a false-positive/false-negative *rate* over a large claim
population. A rate measurement would require a labeled corpus of true and false
claims at scale, which is itself a Phase 2 deliverable (see the "Accuracy
Benchmarking Framework" starter idea in the hackathon brief).

| Claim | Expected | Observed | Correct? |
|-------|---------|---------|---------|
| SVCHOST hash=FE99AE69, run_count=47, last_run=2021-09-15T17:49:04Z | VERIFIED | VERIFIED | Yes |
| SVCHOST hash=FE99AE69, run_count=127 (hallucinated) | CONTRADICTED | CONTRADICTED (observed: 47) | Yes |
| CHROME hash=D999B1BA, last_run=2021-09-14T12:30:00Z (hallucinated) | CONTRADICTED | CONTRADICTED (observed: 2018-09-05T02:19:57) | Yes |
| PSEXEC lateral movement, never verified | REJECTED | REJECTED (no signed verdict) | Yes |
| CHROME.EXE existence only | VERIFIED | VERIFIED | Yes |

Against this designed set:

- **False positives** (claim marked verified when the evidence does not support
  it): **0**.
- **False negatives** (truthful claim marked contradicted): **0** on this set.
  Note the "Prefetch absent → CONTRADICTED" failure mode above *would* produce
  false negatives on a Prefetch-disabled system; it did not arise here because
  every claimed executable had a prefetch artifact.

The two hallucinated values were caught and the real observed values surfaced in
the verdict. The architectural lock on unverified claims (claim 4) functioned as
designed: an unverified claim cannot enter any findings section regardless of how
the agent narrates it.
