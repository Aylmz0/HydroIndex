# Domain Docs

How engineering skills consume this repository's domain documentation.

## Before exploring, read

- **`GLOSSARY.md`** at the repo root.
- **`docs/adr/`** — read ADRs that touch the area you are about to change.
- **`AGENTS.md`** for invariants, verification commands and the module map.

If a file does not exist yet, proceed silently and create documentation lazily
when a term or decision actually needs recording.

## Layout

Single-context repository:

```
/
├── AGENTS.md
├── GLOSSARY.md
├── README.md
├── docs/
│   ├── adr/
│   └── agents/
├── packages/          # Python workspace + SvelteKit web-ui
├── data/              # gitignored local datasets (gold/ tracked fixtures)
└── verification/      # generated gate output, gitignored
```

There is no per-package context file. If the packages later split into
independent contexts, add a repository-level context map and revisit this file.

## Vocabulary

Use the terms defined in `GLOSSARY.md`: **observation**, **measurement**,
**conflict group**, **evidence chain**, **water body**, **digital twin**,
**twin bundle**, **entity workshop**, **provenance**, **habitat guide**,
**seasons**, **catalog**. Do not drift to "record", "average" or "scene" when
one of those precise terms is meant.

## ADR conflicts

If a change contradicts an existing ADR, surface it explicitly:

> _Contradicts ADR-0001 (<decision>) — but worth reopening because…_

Record a new ADR in `docs/adr/` when a decision is expensive to reverse; do not
duplicate glossary or ADR content in this file.
