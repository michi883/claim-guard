# ClaimGuard Architecture

## Overview

ClaimGuard is an MCP server that enforces claim verification architecturally.
An AI forensic agent can form claims freely, but cannot produce verdicts.
Verdicts are HMAC-signed by the server using a key the agent never sees.
The report generator validates signatures before including any claim in any
findings section.

## Trust Boundary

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

## Why HMAC over a per-process random key?

**What it prevents:** The agent cannot forge a verdict. Even if the agent
correctly identifies an artefact and crafts a plausible-looking verdict dict,
without the signing key it cannot produce the correct HMAC-SHA256 signature.
The report generator calls `verify_signature(key)` on every verdict before
including it in any section.

**Intentional tradeoff — ephemeral key:** The signing key is generated from
`os.urandom(32)` at server startup and lives only in memory. Verdicts do not
survive a server restart. This is intentional: it acts as an anti-replay
property. A verdict signed in one session cannot be injected into a later
session with a different evidence state. If persistence is needed (Phase 2),
the key would need to be stored in a secure key store with appropriate access
controls.

**Key is override-able for testing:** The environment variable
`CLAIMGUARD_KEY_HEX` allows pinning the key to a fixed value for deterministic
test runs. This is only for test infrastructure; production deployments should
not set this variable.

## What the agent CAN do

- Form claims about process execution (or other claim types in Phase 2).
- Register claims via `register_claim` — this is cheap and does no verification.
- Call `verify_claim` to trigger evidence-based verification.
- Read verdict outcomes (verdict, confidence, field_checks, summary).
- Call `get_verified_report` to see the structured report.

## What the agent CANNOT do

- Produce verdicts. Only ClaimGuard's `verify_claim` tool creates verdicts.
- Forge signatures. The signing key is never transmitted to the agent.
- Bypass the report generator. `get_verified_report` validates every signature
  on every verdict before including it in the confirmed section.
- Include findings without routing through ClaimGuard. Any prose the agent
  writes outside the `get_verified_report` output is not backed by a signed
  verdict and therefore not part of the verified report.

## Where the system trusts the MCP transport

ClaimGuard trusts the integrity of the stdio channel between Claude Code and
the server process. An adversary with the ability to modify the stdio stream
could in principle inject or modify MCP messages. This is outside ClaimGuard's
scope: on SIFT, the agent and server run on the same host under the same user,
so the stdio channel has the same security posture as any inter-process
communication on that host.

## Component summary

| Component | Responsibility |
|-----------|---------------|
| `schema.py` | Enums, dataclasses, HMAC sign/verify, signing key management |
| `verifier.py` | pyscca-based prefetch parsing; independent of MCP transport |
| `server.py` | FastMCP wrappers; in-memory claim/verdict stores |
| `demo/run_demo.py` | In-process demo; does not use MCP transport |
| `tests/test_verifier.py` | pytest tests; verifier tested in isolation |
