# Architecture Decision Records

This directory holds decisions that are expensive to reverse and affect more
than one package or the product contract (for example stack boundaries, CSP and
asset policy, evidence-chain semantics, read-only data boundaries).

## Format

- File name: `NNNN-short-title.md` (four-digit sequence).
- Sections: `Status`, `Context`, `Decision`, `Consequences`, `Alternatives`.
- Keep each ADR short and link to code or glossary terms instead of copying
  them.

Read the ADRs touching an area before changing it. If a change contradicts an
existing ADR, state the conflict in the PR and add a superseding ADR rather than
silently editing history. Vocabulary lives in `GLOSSARY.md`.
