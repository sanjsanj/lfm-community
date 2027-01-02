---
description: Public guardrails, catalog validation, and Planner ↔ Builder handoff workflow for /lfm Community Hub.
---

# `/lfm` Community Hub — Project Rules

## Public Repo Guardrails
- **Public-Only Content:** This repository is public (`sanjsanj/lfm-community`). Never commit secrets, API keys, PII, machine-local paths, or private internal notes.
- **Zero-Dependency Python Tooling:** Keep `tools/add_game.py` strictly Python 3.11+ standard library only (no third-party packages), and preserve the `data/coop_catalog.json` schema and GitHub Actions workflows (`.github/workflows/`).
- **GitHub Pages Boundary:** Only `public/` and `data/coop_catalog.json` are published by `.github/workflows/pages-deploy.yml`.

## Verification & Git
- **Validate:** Run `python tools/add_game.py --validate` before committing any catalog or validator changes.
- **Commit & Push:** Stage relevant files only, commit cleanly, and push with bare standalone `git push` (retry `BypassSandbox: true` if blocked).

## Workflow (`plans/HANDOFF.md`)
- **Handoff Loop:** On **"go"**/**"next plan"** (`READY_FOR_AG`/`NEEDS_FIX`), set `IN_PROGRESS`, execute Active Batch sequentially (1 verified commit/plan), update **Latest Summary**, roll any out-of-scope **"Also Consider"** observations (edge cases, schema/UX tweaks, follow-up risks) into `## Review Notes` tagged `Also Consider (AG):`, set `READY_FOR_REVIEW`, commit, and push.
- **Planner Review:** On `READY_FOR_REVIEW`, explicitly triage every `Also Consider (AG):` item in `## Review Notes` (fix now via `NEEDS_FIX`/new plan, defer to backlog, document in `AGENTS.md`, or dismiss with a brief reason) and clear resolved notes.
