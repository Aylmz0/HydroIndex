# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues in `Aylmz0/HydroIndex`. Use
the `gh` CLI for all operations.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body-file <path>`. Put
  multi-line bodies in a file and pass it with `--body-file`.
- **Read an issue**: `gh issue view <number> --repo Aylmz0/HydroIndex --json number,title,body,labels,comments`.
  Always request explicit JSON fields and filter with `jq` when needed. Never
  rely on the deprecated bare comment viewer.
- **List issues**: `gh issue list --repo Aylmz0/HydroIndex --state open --json number,title,body,labels,comments`
  with appropriate `--label` and `--state` filters.
- **Comment**: `gh issue comment <number> --repo Aylmz0/HydroIndex --body-file <path>`
  for multi-line bodies; `--body "..."` is fine for a single line.
- **Labels**: `gh issue edit <number> --repo Aylmz0/HydroIndex --add-label "..."` / `--remove-label "..."`.
- **Close**: `gh issue close <number> --repo Aylmz0/HydroIndex`.

## Claiming and lanes

Claims use the fleet claim tool before implementation starts:

```bash
orca-claim --repo Aylmz0/HydroIndex --issue <number> --lane <lane>
```

Use the lane label already on the issue (`lane:frontend`, `lane:shared`,
`lane:docs`, or the label added by the Lead). Do not start work on an issue
claimed by another active lane.

## Issue and PR cross-reference rules

- A PR that closes an issue states `Fixes #<number>` in the PR body.
- Related but non-closing work uses `Refs #<number>` or `Part of #<number>`.
- Reference the issue or PR number in handoff comments; quote exact commit SHAs
  and verification output rather than summarising unverified results.
- Keep one issue per branch and one PR per issue.

## Wayfinding operations

- **Map**: create a tracking issue, write its body via `--body-file`, and label
  it `wayfinder:map` when that flow is in use.
- **Child ticket**: link as a GitHub sub-issue where available; fallback is a
  task list in the map plus `Part of #<map>` at the top of the child body.
- **Blocking**: use GitHub native dependencies where available; otherwise add a
  `Blocked by: #<number>` line to the body.
- **Resolve**: comment the answer via `--body-file`, close the issue, and append
  context to the map.
