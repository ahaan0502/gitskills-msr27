# Experiment run registry

This registry gives every E3-E5 execution a stable, double-anonymous run ID. Run-specific methodology/results are recorded in this directory; large generated artifacts remain under the matching ignored `outputs/runs/<run-id>/` directory.

## Run ID convention

```text
<experiment>-r<number>-<purpose>
```

Examples include `E3-r01-primary` and `E3-r02-e6-stratified`. An E6 rerun keeps the original experiment identifier and records E6 as the triggering experiment and the primary run as its parent.

## Registry

| Run ID | Experiment | Purpose | Parent run | Status | Results record |
| --- | --- | --- | --- | --- | --- |
| `E3-r01-primary` | E3 | Primary structural convergence analysis | — | complete | [run record](E3-r01-primary.md) |
| `E4-r01-primary` | E4 | Primary phrasing convergence analysis | — | complete | [run record](E4-r01-primary.md) |
| `E5-r01-primary` | E5 | Primary topic coverage and semantic-diversity analysis | — | Primary body-prose analysis complete; deferred sensitivities documented | [run record](E5-r01-primary.md) |
| `E3-r02-e6-authorship` | E3 | E6 authorship-stratified structural rerun | E3-r01-primary | complete | [run record](E3-r02-e6-authorship.md) |
| `E3-r03-e6-language` | E3 | E6 language-stratified structural rerun | E3-r01-primary | complete | [run record](E3-r03-e6-language.md) |
| `E3-r04-e6-joint` | E3 | E6 joint authorship/language structural rerun and regression | E3-r01-primary | complete | [run record](E3-r04-e6-joint.md) |
| `E4-r02-e6-authorship` | E4 | E6 authorship-stratified phrasing rerun | E4-r01-primary | complete | [run record](E4-r02-e6-authorship.md) |
| `E4-r03-e6-language` | E4 | E6 language-stratified phrasing rerun | E4-r01-primary | complete | [run record](E4-r03-e6-language.md) |
| `E4-r04-e6-joint` | E4 | E6 joint authorship/language phrasing rerun and regression | E4-r01-primary | complete | [run record](E4-r04-e6-joint.md) |
| `E5-r02-e6-authorship` | E5 | E6 authorship-stratified semantic rerun | E5-r01-primary | complete | [run record](E5-r02-e6-authorship.md) |
| `E5-r03-e6-language` | E5 | E6 language-stratified semantic rerun | E5-r01-primary | complete | [run record](E5-r03-e6-language.md) |
| `E5-r04-e6-joint` | E5 | E6 joint authorship/language semantic rerun and regression | E5-r01-primary | complete | [run record](E5-r04-e6-joint.md) |

The nine E6-triggered reruns above retain distinct IDs, record their corresponding primary runs as parents, and never overwrite those primary runs.

## Run rules

- A run ID is never reused.
- Each run has one committed Markdown record and one matching ignored output directory.
- Long-running runs use durable batch parts, progress logs, and completion markers; a final output without its completion marker is incomplete.
- Run records identify the data revision, methodology version, scripts, parameters, population, exclusions, outputs, validation, and limitations.
- Primary, sensitivity, and E6-stratified runs remain separate until final compilation.
- `docs/results/E3-results.md`, `E4-results.md`, and `E5-results.md` are cumulative result documents and should link back to the run records.
- No run record may contain author names, emails, repository-owner names, raw repository names, raw skill text, or raw commit messages.

Use [RUN-TEMPLATE.md](RUN-TEMPLATE.md) when creating a new run record.
