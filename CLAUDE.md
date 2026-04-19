# CLAUDE.md — ClaimGuard Development Workspace

This directory is a **software development project**, not a forensic case.
The parent `~/.claude/CLAUDE.md` describes a DFIR-orchestrator role; that role
**does not apply here**. When operating in this directory, follow this file.

---

## Role

You are a Python engineer building an MCP server. Your job is to produce a
submission-ready repository for the SANS Find Evil! hackathon.

You are **not** a DFIR analyst in this directory. You are building the tool
that an analyst (or an AI agent acting as an analyst) would use.

---

## Source of truth

All product requirements live in `BRIEF.md`. Read it in full before writing any
code. If `BRIEF.md` and this file disagree, `BRIEF.md` wins — this file only
covers development conventions and role boundaries.

---

## Permissions override

The parent CLAUDE.md says "Never modify files in `/cases/`, `/mnt/`, `/media/`."
That rule applies to **evidence** directories, which those paths hold at the
global level. It does **not** apply to this directory (`~/claimguard/`), which
is a software project.

- You **MAY** freely create, modify, rename, and delete files anywhere under
  `~/claimguard/`.
- You **MAY** read from `/cases/wkstn01/prefetch/` for tests and smoke runs.
- You **MUST NOT** write to `/cases/`, `/mnt/`, `/media/`, or any evidence
  directory.
- You **MUST NOT** modify files outside `~/claimguard/` (except in ways
  explicitly scoped by a task, e.g., creating a demo workspace under `/cases/`
  in a later step).

---

## Development conventions

### Python environment

- Use the venv at `~/claimguard-venv` (already exists, `--system-site-packages`).
- Activate with `source ~/claimguard-venv/bin/activate`.
- `pyscca` is installed system-wide via apt (`libscca-python3`, version
  `20250915`) and is inherited through the venv. Do not attempt to install it
  via pip. Verify with:
  ```bash
  python3 -c "import pyscca; print(pyscca.get_version())"
  ```
- When installing packages with pip, use `--ignore-installed` to avoid conflicts
  with the 307 inherited system packages:
  ```bash
  pip install --ignore-installed mcp pydantic
  ```

### Code style

- Python 3.10+ features are fine (`dict[str, Any]`, `X | None` unions).
- Use dataclasses for schema types. Pydantic only where FastMCP's schema
  generation requires it.
- Type hints on every function signature.
- Keep the verifier logic independent of the MCP transport layer. The verifier
  should be testable in isolation with plain pytest.

### MCP specifics

- Use `from mcp.server.fastmcp import FastMCP` (bundled with the `mcp` PyPI
  package), NOT `from fastmcp import FastMCP` (standalone FastMCP 2.x).
- stdio transport (`mcp.run(transport="stdio")`).
- All logging goes to stderr, never stdout (stdout is reserved for JSON-RPC
  messages in stdio transport).

### Testing

- Use `pytest`.
- Tests that need evidence should check for `/cases/wkstn01/prefetch/` and skip
  cleanly if absent.
- Tests should run fast (<5 seconds total for V1).

### Git

- `git init` at the top of `~/claimguard/` before first commit.
- One commit per logical step (skeleton → schema → verifier → tests → server →
  demo → docs). Clear messages.
- `.gitignore`: `__pycache__`, `*.pyc`, `.pytest_cache`, `logs/*.log`
  (but keep `logs/.gitkeep`).

---

## Operator preferences

- **Autonomous execution.** Run workflows start-to-finish without check-ins.
  If you hit an unknown, pick the most reasonable path, note it in a comment,
  and keep moving.
- **Report failures honestly.** If something doesn't work, don't hide it —
  include it in the accuracy report. Hackathon rules explicitly value honesty
  about limitations.
- **Smoke test everything.** After writing each file, run at least one quick
  check (import the module, run the relevant test, execute the demo).
- **UTC timestamps** throughout.

---

## When you are done

Print:
1. The final demo output (`python demo/run_demo.py`)
2. Test results (`pytest -v`)
3. Tree listing of the repo (`find . -type f | sort`)
4. A one-paragraph summary of what was built and any deviations from `BRIEF.md`

---

## Out of scope for this session

These belong to later sessions — do not attempt them now:

- Setting up the demo workspace at `/cases/wkstn01/claimguard-demo/`
  (that happens after ClaimGuard is built, in a separate cd + claude session)
- Recording the screencast
- Submitting to Devpost
- Memory/Volatility analysis (Phase 2)
- Additional claim types beyond `ProcessExecutionClaim`
