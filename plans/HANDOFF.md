# Handoff Queue — Planner ↔ Antigravity IDE

Lightweight rolling task queue (`<= 3 KB`). Keep entries strictly public-safe (no secrets, PII, or private internal notes).

- **Status:** `IDLE` (`IDLE` | `READY_FOR_AG` | `IN_PROGRESS` | `READY_FOR_REVIEW` | `NEEDS_FIX`)
- **Active Batch (in order):** None
- **Up Next (Held for Review Gate):** None
- **Last Updated By:** Workflow Init (`2027-01-02`)

## Batch Rules (Antigravity IDE)
- Keep **Active Batch** to tightly coupled tasks (one verified commit per task; run `python tools/add_game.py --validate` on catalog/tooling edits). Stop and hand back if validation fails or hits a blocker.
- Never auto-start **Up Next** items. On completion, update **Latest Summary**, roll any out-of-scope **"Also Consider"** observations (edge cases, schema/tooling tweaks, follow-up risks spotted while coding) into **Review Notes** tagged `Also Consider (AG):` (clearing any resolved prior notes), set `READY_FOR_REVIEW`, commit, and run standalone `git push`.

## Review Rules (Planner)
- During `READY_FOR_REVIEW`, explicitly triage every `Also Consider (AG):` bullet in **Review Notes** so nothing is dropped: (1) fix now (`NEEDS_FIX` or a new plan), (2) defer to backlog / **Up Next**, (3) document in `AGENTS.md`, or (4) explicitly dismiss with a brief reason. Clear resolved notes once triaged.

## Latest Summary
- *(Latest completed batch summary goes here with commit SHAs and validation results.)*

## Review Notes
- *(Planner `NEEDS_FIX` directives, or AG `Also Consider (AG):` follow-ups for Planner triage during `READY_FOR_REVIEW`. Clear once triaged.)*
