---
id: browser-evidence-guide
domain: reference
tags:
  - browser-automation
  - evidence
related:
  - agent-verification-playbook
  - testing
---

## Purpose

Browser automation is available on the host as a **manual evidence** tool, not a test layer. It answers what API parity
cannot: rendered layout and clipping, real Plotly output, PNG/PDF artifact placement, SPA routing, console traces.

## Availability and the unavailable verdict

Probe with `agent-browser --version` and `npx playwright --version`. A failed probe makes the capability unavailable:
record that and fall back to API-parity evidence; never report rendered behaviour as verified. Like the `inspect:pdf`
typed-unavailable contract ([Recipe 13](agent-verification-playbook.md)), a missing tool is never a silent pass.

## Use / do not use

| Use | Do not use |
|---|---|
| Rendered layout and label geometry | Proving the API contract, filters, sorting, pagination or search (rule 18) |
| Export artifact placement (PNG/PDF) | Replacing a twin pytest or Vitest module |
| Real-browser auth, cookie, SPA and console/network traces | Adding a CI browser gate or browser coverage |

## Recorded usage
- `agent-browser --version`
- `agent-browser session id --scope worktree --prefix task<id>`
- `agent-browser --session <id> --init-script .ai/tmp/<task>/probe.js open http://localhost:5173/login`
- `agent-browser --session <id> eval "window.__p.report()"`

The tool's own `--help` is the syntax reference; add commands only after they are recorded as used.

## Session and scratch discipline

- One session per task, prefixed with the task id.
- Target the dev stack (`.\Makefile.ps1 up`: app :8010, Vite :5173) or [Recipe 14](agent-verification-playbook.md)'s
  staged origin; [Recipe 1](agent-verification-playbook.md) still owns login rate limits and isolation rules.
- All scratch and evidence go under `.ai/tmp/<task>/` (AGENTS.md rule 17); never write elsewhere in the tree.

## Evidence record

- Save JSON plus the tool and browser versions and `git rev-parse HEAD`; record digests, not bodies, for big artifacts.
- Evidence never replaces a gate and never authorizes a release.

## Non-goals

- No Playwright dependency in `frontend/package.json` or `uv`.
- No browser tests in `check`, `test-all` or the coverage gate, and no CI browser gate.
- No `Makefile.ps1` target until a second consumer needs one.

## Related Docs

- [Agent verification playbook](agent-verification-playbook.md); [Testing](../06-backend/testing.md) — per-run databases
  and the browserless verification tiers.
