---
id: doc-maintenance-rules
domain: overview
tags:
  - documentation
  - governance
  - rules
related:
  - overview.md
---

## Purpose

Mandatory reference for agents and guidance for humans when creating, updating, or splitting documentation. Read this before any task that modifies files under `docs/`.

## Main Concepts

- **Single source of truth:** Each fact lives in exactly one file.
- **Translate on touch:** All docs are English-only.
- **No silent dropping:** Unclear content goes to `docs/.tmp/`.
- **Frontmatter is contract:** Every domain doc starts with YAML frontmatter.

## Update Triggers

Update docs for:
- New features (new endpoints, components, modules)
- API changes (request/response format, status codes)
- Schema changes (new tables, columns, enums)
- Security changes (auth flow, access control, rate limits)

Do NOT update for:
- Minor refactoring
- Bug fixes
- Cosmetic changes
- Code comments

## File Placement Rules

- Numbered prefixes: `00-overview/`, `01-auth/`, `02-dashboards/`, etc.
- Flat structure preferred; max depth 2 levels.
- Group related docs by number prefix and domain folder.
- Use `99-reference/` for guides and external docs.

## Naming Conventions

- Use `kebab-case` for all filenames.
- Lowercase only; numbers for ordering.
- Cross-cutting root entry points are the only uppercase exception: `SPEC.md` and `ROADMAP.md`.
- Specific names at deeper levels (e.g., `schema-core.md`).
- Avoid generic names like `misc.md` or `notes.md`.

## Frontmatter Requirements

Every domain doc starts with YAML frontmatter:

```yaml
---
id: unique-identifier
domain: folder-name
tags:
  - relevant-tag-1
  - relevant-tag-2
related:
  - related-doc-id
---
```

Required fields: `id`, `domain`, `tags`, `related`.

## Content Quality Rules

- Every doc must have `## Purpose` section.
- Include `## Main Concepts` when applicable.
- Omit empty sections; mark TODOs in `docs/.tmp/`.
- Use tables for structured data.
- Link to relevant files using relative paths.

## Cross-Linking Strategy

- Reference SSOT (single source of truth) documents.
- Use relative paths: `[Text](../01-auth/auth-api.md)`.
- Include summary + cross-link rather than full copy.
- Verify all links are valid before commit.

## Doc Splitting Threshold

- **Soft threshold:** 800 lines — consider splitting.
- **Hard threshold:** 1000 lines — must split.
- Split at `##` boundaries into logical sections.
- Create new file in same domain folder.
- Update cross-links and related references.

## Translation Rules

- All documentation must be in English.
- No separate translation pass; translate during edits.
- Do not commit non-English content.
- Temporary uncertain content goes to `docs/.tmp/`.

## Agent Enforcement

Agents must:
- Read this file before modifying any `docs/` content.
- Verify frontmatter on all new/modified docs.
- Check for English-only text.
- Ensure cross-links use relative paths.
- Validate line count against splitting threshold.

## Checklist Templates

### New Feature

- [ ] Created new doc with frontmatter
- [ ] Added to `## Related Docs` in parent docs
- [ ] Linked from relevant existing docs
- [ ] Purpose and Main Concepts sections included
- [ ] Cross-links use relative paths

### API Change

- [ ] Updated endpoint documentation
- [ ] Updated request/response examples
- [ ] Updated status codes if changed
- [ ] Updated cross-linked docs
- [ ] Verified all examples compile/run

### Schema Change

- [ ] Updated table/column definitions
- [ ] Updated enum values
- [ ] Updated relationships and constraints
- [ ] Updated `schema-core.md` if core change
- [ ] Added migration notes if required

### Doc Splitting

- [ ] Identified natural break at `##` boundary
- [ ] Created new file with proper frontmatter
- [ ] Moved content preserving structure
- [ ] Updated cross-links in both files
- [ ] Updated `related` arrays in frontmatter

## Documentation inventory

One row per category, never per file. This table is the only inventory: the authoritative source, the
owner, the lane that checks it and the review cadence of every normative document in the repository
are stated here and nowhere else, so a second mapping is a defect even when it currently agrees. The
`source` cell names a repository-relative file, a directory written with a trailing `/`, or a `/**`
prefix; a directory row classifies every document below it, which is why eighteen `docs/` rows cover
the whole tree without naming a file twice.

The `check` column names a lane that exists. `roadmap-check` is `roadmap.py check` (the
[checks contract](development-process.md#checks)); `docs-audit --due` is the read-only review-cadence
gate; `config-check --offline` and `config-check --contracts`, `api-inventory -Check` and
`npm run check` are the lanes their own owners run. `semantic review` means no machine check decides
the claim and the monthly sweep reads the document against its source of truth.

| category | owner | source | check | cadence |
| --- | --- | --- | --- | --- |
| Product specification | tech-lead | docs/SPEC.md | `roadmap-check` (docs-link; the root entry point is frontmatter-exempt) | 31 days |
| Documentation hub and reading guide | tech-lead | docs/README.md | `roadmap-check` (docs-link; the root entry point is frontmatter-exempt) | 31 days |
| Overview, process and documentation governance | tech-lead | docs/00-overview/ | `roadmap-check` (docs-link, frontmatter, inventory and review shape); `semantic review` for the execution-batch contract; `docs-audit --due` for the record below | 31 days |
| Architecture decision records | tech-lead | docs/90-adr/ | `roadmap-check` (docs-link, frontmatter); `semantic review` for supersession and the rejected alternative | 31 days |
| Authentication contracts | tech-lead | docs/01-auth/ | `api-inventory -Check` (operation coverage); `roadmap-check` (docs-link, frontmatter) | 31 days |
| Dashboard contracts | tech-lead | docs/02-dashboards/ | `api-inventory -Check`; `roadmap-check` | 31 days |
| Processing contracts | tech-lead | docs/03-processing/ | `api-inventory -Check`; `roadmap-check` | 31 days |
| Admin contracts | tech-lead | docs/04-admin/ | `api-inventory -Check`; `roadmap-check` | 31 days |
| Health contracts | tech-lead | docs/05-health/ | `api-inventory -Check`; `roadmap-check` | 31 days |
| Backend architecture and configuration standards | tech-lead | docs/06-backend/ | `config-check --offline` (configuration catalog and environment reference); `roadmap-check` | 31 days |
| Frontend architecture and interaction standard | tech-lead | docs/07-frontend/ | `npm run check` (generated API types); `roadmap-check` | 31 days |
| Security standards | tech-lead | docs/08-security/ | `roadmap-check` (docs-link, frontmatter); `semantic review` for the threat model and the access matrix | 31 days |
| Database schemas and index policy | tech-lead | docs/09-database/ | `roadmap-check`; `semantic review` against the migrations and their revisions | 31 days |
| Deployment, capacity and operations | tech-lead | docs/10-deployment/ | `config-check --offline` (the deployment configuration); `roadmap-check` | 31 days |
| Operator guides and runbooks | tech-lead | docs/11-guides/ | `roadmap-check` (docs-link, frontmatter); `semantic review` for the procedure steps | 31 days |
| Reference, verification and capability inventory | tech-lead | docs/99-reference/ | `api-inventory -Check` (capability inventory); `config-check --offline` (configuration reference); `roadmap-check` | 31 days |
| Roadmap entry point and generated views | tech-lead | docs/ROADMAP.md | `roadmap-check` (generated-region byte parity, docs-link) | 31 days |
| Track documents and accepted-milestone archive | tech-lead | docs/roadmap/ | `roadmap-check` (roadmap links and track coverage) | 31 days |
| Milestone registry | tech-lead | .ai/roadmap.yaml | `roadmap-check` (status vocabulary, render parity) | 31 days |
| Objective ledger | tech-lead | .ai/objectives.yaml | `roadmap-check` (typed loader shape, disposition rules) | 31 days |
| Repository agent instructions | tech-lead | AGENTS.md | `semantic review` | 31 days |
| Scoped agent configuration and skills | tech-lead | .agents/ | `roadmap-check` (skill link and anchor resolution) | 31 days |
| Task schema and templates | tech-lead | .ai/tasks/templates/ | `roadmap-check` (record schema including the batch shape, task fields) | 31 days |
| API contracts and generated client types | tech-lead | .ai/context/openapi.json | `config-check --contracts` (OpenAPI to TypeScript); `npm run check` | 31 days |
| Configuration catalog and repository context standards | tech-lead | .ai/context/ | `config-check --offline`; `api-inventory -Check` (the inventory artifact) | 31 days |

## Ownership and review cadence

The full sweep of the inventoried key normative documents is a deliberate policy: **monthly**, owned
by `tech-lead`, and recorded in the table below rather than in a reporting habit. The sweep reads each
category against its code, contract and decisions and records one finding per contradiction — the
document, the claim, the source of truth and the correction — in the report the record names. A
finding the sweep did not fix is routed to a task or a ruling; a report that drops one is not a sweep.

The record is the table beneath this paragraph: it carries the current policy state, and the sweep log
below it carries the history that evidences the date. `roadmap.py docs-audit --due` reads the record
and the report it names: it exits `1` when the record is missing, when the report does not exist, when
`last_review` moved without that report evidencing the date, or when `next_due` has elapsed, and `0`
otherwise. The shared `check` lane publishes the same facts as warnings only, because unrelated work
must not redden for a cadence defect (see [Checks](development-process.md#checks)).

| owner | cadence_days | last_review | next_due | scope | report |
| --- | --- | --- | --- | --- | --- |
| tech-lead | 31 | 2026-12-11 | 2027-01-11 | The key normative categories of the inventory above: the product specification, the overview and process documents (including the execution-batch contract), the decision register, the architecture decision records, the five API contract sets, the backend, frontend, security and database standards, deployment, the operator guides and the roadmap views | docs/00-overview/doc-review-2026-12.md |

The sweep log is append-only and lives here with the record, so the policy never needs a document per
month. Each row names the sweep date, what it actually covered, how many findings it raised and where
the report and the next due date are.

| Sweep | Owner | Scope covered | Findings | Report | Next due |
| --- | --- | --- | --- | --- | --- |
| 2026-12-11 | `tech-lead` | The product specification, the system overview, this document, the six track documents and the seven declared broken anchors; the five API contract sets were read for their cross-references only | 7 raised: 6 corrected in this change set, 1 routed with an owner | [doc-review-2026-12.md](doc-review-2026-12.md) | 2027-01-11 |
| 2026-12-13 | `tech-lead` | The thirteen categories the 2026-12-11 pass disclosed as unverified: the five API contract sets, the backend, frontend, security and database standards, deployment and operations, the operator guides and runbooks, the architecture decision records and the decision register | 28 raised: 1 corrected in this change set, 1 verified with no change needed, 2 pending a maintainer decision and 24 routed with an owner and a date | [doc-review-2026-12.md](doc-review-2026-12.md) | 2027-01-11 |

## Links and anchors

Every relative link and every heading anchor under `docs/` resolves, and the rule that decides
whether one resolves is GitHub's: the heading is lower-cased, punctuation is dropped except `-` and
`_`, each space becomes one `-`, and a repeated heading receives `-1`, `-2` in document order. `_`
survives because it is a word character, which is why `#4-idx_aggregated_data_dims_gin` resolves.
Headings are the anchors the checks read, and an `<a id="…">` element does not satisfy them, so a
section that must stay linkable carries a heading whose text produces the anchor its callers use.

Three rules follow, and they apply to the author of a link, not to the checker:

- Link to the section that answers the question, not to the nearest document that mentions it. A
  target that resolves but does not carry the content is still a broken link.
- When the content exists and the anchor does not, add the heading over that content. When the
  content moved, correct the target to where it moved. Never delete the link to make a gate pass.
- A link to a plan, a report or a scratch path dies with its artifact (see
  [Retention and hygiene](development-process.md#retention-and-hygiene)); a durable document links to
  something that outlives the milestone.

The checks themselves — which lane runs what, and what each verdict means — are the
[checks contract](development-process.md#checks). This section states the anchor rule the links are
written against and the repair rule; it does not restate the contract.