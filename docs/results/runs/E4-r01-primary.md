# E4-r01-primary

Status: complete; Steps 1-8 complete.

## Run identity

- Experiment: E4
- Purpose: Primary phrasing convergence analysis
- Parent run: —
- Triggering experiment: —
- Data revision: GitSkills pinned revision documented in the project README
- Methodology: [E4 experiment plan](../../experiments/E4.md)
- Output directory: `outputs/runs/E4-r01-primary/`

This record will contain the frozen population, text-normalization version, parameters, validation, results, and limitations for this run only.

## Step 1 - input inventory and denominator freeze

The inventory script is [scripts/26_e4_input_inventory.py](../../../scripts/26_e4_input_inventory.py). It records aggregate-only schema, counts, cohort denominators, text-view availability, and E1 language-status tables under `outputs/runs/E4-r01-primary/step1_input_inventory/`. No raw text, n-grams, repository names, or identifying metadata are written.

The frozen population contains 1,877,981 distinct representatives and 3,797,117 artifact occurrences. The E0-valid window from 2025-10 through 2026-07 contains 457,985 representatives: 1,265, 3,578, 6,615, 20,918, 49,234, 78,540, 84,062, 86,254, 85,855, and 41,664 by cohort, respectively. The `other_or_undated` group contains 1,419,996 representatives; only 152 have a first-commit date outside the E0 window.

Description text is available for 1,698,745 representatives (90.456%) and body prose for 1,864,319 (99.273%). E1 language output has 1,877,981 rows and 1,877,981 distinct `file_sha` values. Known language labels cover 1,626,960 descriptions and 1,815,702 bodies. The inventory also records 44,838 parser-error rows, 6,138 symlink-like rows, 2 empty rows, and E0 catalog/template/bulk flags and repository ranks.

Step 1 is complete. The Step 2 section below records the normalization build.

## Step 2 - versioned text normalization and feature build

The tested normalization module is [src/gitskills/phrasing.py](../../../src/gitskills/phrasing.py), version `e4-phrasing-v1`, and the durable builder is [scripts/27_e4_build_text_features.py](../../../scripts/27_e4_build_text_features.py). The implementation uses Unicode NFKC normalization and case-folding, masks URLs, inline code, and numeric strings, removes punctuation through tokenization, and applies no translation or language-specific stopword list. It writes scalar token/type/TTR features and language/status metadata; normalized tokens are transient and are not retained for every representative. Later n-gram aggregation will stream the same normalization by shard.

The first single-cursor build reached 1,790,000 of 1,877,981 rows and then stalled for more than a day without a new checkpoint. The first sharded build completed two shards and then stopped advancing within a 1,000-row batch; the worker remained CPU-active but had no per-record heartbeat, so the cause could not be localized. Both incomplete outputs were stopped and discarded at the user's request.

The final method uses bounded URL/code/number regexes, deterministic hash-partitioned input shards, independent DuckDB connections, 250-row checkpoints, a live heartbeat JSON, and slow-record diagnostics that report only shard/index and text lengths. It processed all 1,877,981 representatives across 16 shards and 7,519 batches in 2,215.81 seconds. The final Parquet contains 1,877,981 rows and 1,877,981 distinct `file_sha` values, with a completion marker and `e4-phrasing-v1` version. Tests pass with 32 tests. Step 2 is complete.

## Step 3 - text-view and language validation

The validator is [scripts/28_e4_validate_text_features.py](../../../scripts/28_e4_validate_text_features.py). It writes aggregate metrics and a deterministic anonymized 200-row sample under `outputs/runs/E4-r01-primary/step3_text_validation/`. The sample recomputes normalized description/body token counts, type counts, and TTRs from E0 text fields and compares them with the published feature table. It also checks E1 language labels/statuses, parser-error flags, row/distinct counts, phrasing version, and absence of raw-text/token-array columns.

All checks passed: 200/200 sample rows matched both text views, languages, statuses, and parser flags; full-table language, status, and parser-flag checks matched 1,877,981/1,877,981 rows; and no forbidden raw-text or token-array columns were present. Step 3 is complete. The Step 4 section below records the overall lexical analysis.

## Step 4 - overall lexical diversity

The aggregate script is [scripts/29_e4_overall_lexical.py](../../../scripts/29_e4_overall_lexical.py). It streamed the 16 existing input shards and produced scalar record metrics, view summaries, length-bucket summaries, and top-token coverage under `outputs/runs/E4-r01-primary/step4_overall_lexical/`. It processed all 1,877,981 representatives into 5,633,943 view records across 1,883 durable parts.

Description text has median 27 normalized tokens, 24 types, and median TTR 0.889. Body prose has median 352 tokens, 195 types, and median TTR 0.543. Combined prose has median 379 tokens, 199 types, and median TTR 0.519. Mean token counts are 33.8, 601.7, and 635.5 for description, body, and combined views, respectively. The top 1,000 normalized types cover 65.6% of description tokens, 66.9% of body-prose tokens, and 66.6% of combined-prose tokens. Length buckets are retained to avoid treating TTR differences caused by text length as phrasing convergence.

Step 4 is complete. Steps 5-8 are documented below and complete.

## Step 5 - cohort lexical and n-gram trends

The first single-process n-gram pass was stopped after slow progress. It used one process with 20,000 retained candidates per group, causing expensive Python tokenization, document-frequency set updates, and counter pruning. A first `ProcessPoolExecutor` parallel attempt failed before processing because Windows multiprocessing pipes returned `WinError 5`. Benchmarking showed shard reads and 1,000-row tokenization were fast; unbounded counters and pruning were the bottleneck. The final run used [scripts/30_e4_cohort_ngrams.py](../../../scripts/30_e4_cohort_ngrams.py) with four independent external Python shard workers and two passes: bounded Space-Saving candidate discovery, then exact counting for retained candidates. Candidate discovery completed all 16 shards, and the corrected aggregate/ranking CTE plus `--resume-candidates` preserved those outputs. Exact counting processed all 457,985 dated representatives. The run produced 372,800 supported candidate rows and 50,365 early/latest trend rows with a 10,000-candidate cap and 50-document support threshold.

Median description length increased from 30 to 41 normalized tokens between 2025-10 and 2026-07 while median description TTR declined from 0.887 to 0.844. Median body length increased from 420 to 497 tokens while median body TTR increased slightly from 0.500 to 0.506. Combined prose median length increased from 460 to 546 tokens and median TTR from 0.474 to 0.484. N-gram strings remain in ignored aggregate outputs only; committed documentation reports counts and metrics without exposing low-frequency phrases.

Step 5 is complete. Step 6 is documented below.

## Step 6 - style and boilerplate

The implementation is [scripts/31_e4_style_boilerplate.py](../../../scripts/31_e4_style_boilerplate.py). It processed all 1,877,981 representatives in 1,075.94 seconds. Imperative detection uses a fixed English sentence-start cue list, second-person detection uses English second-person pronouns, and non-English or unsupported rows are reported as `unknown_or_unsupported`. The step also summarizes Step 5 candidate phrases at document-frequency threshold 50 without copying phrase strings into committed documentation, and reports exact normalized whole-view duplicates as a separate conservative repetition signal.

English-eligible shares in 2025-10 versus 2026-07 were 84.0% versus 79.8% for descriptions, 90.9% versus 80.8% for body prose, and 83.0% versus 77.6% for combined prose. Among eligible rows, imperative-cue prevalence was 68.0% versus 69.9% for descriptions, 47.4% versus 79.4% for body prose, and 80.8% versus 90.7% for combined prose. Second-person prevalence was 6.2% versus 7.3%, 52.2% versus 58.6%, and 53.7% versus 60.1% for those same views. Exact normalized duplicate-row shares were 8.9%, 2.1%, and 0.5% in the first cohort and 8.7%, 4.3%, and 3.1% in the last cohort for description, body, and combined views, respectively.

These style values are deterministic cue prevalences rather than full syntactic parses. Exact whole-view repetition is narrower than near-duplicate boilerplate. Step 6 is complete. The Step 7 section below records reuse and repository sensitivities.

## Step 7 - reuse and repository sensitivities

The sensitivity implementation is [scripts/32_e4_sensitivities.py](../../../scripts/32_e4_sensitivities.py). It repeats the dated-cohort lexical summaries for distinct representatives, copy-inclusive artifact occurrences, separate and joint E0-flag exclusions, a `repo_rank <= 50` cap, and location strata. The dated primary population contains 457,985 representatives; copy-inclusive occurrences contain 1,568,152 rows joined to those representatives. Primary median description/body token counts are 27/324, versus 26/373 for copy-inclusive occurrences. Excluding catalog, template, bulk, and all three flags jointly gives medians 27/328, 27/315, 29/327, and 29/319. The repository-cap population contains 353,286 representatives and has medians 28/328.

Location-stratum medians are 29/357 tokens for canonical, 25/300 for skills-dir, and 21/265 for other, reported as description/body respectively. Description/body language agreement among rows with both languages detected is 96.45% for distinct representatives and 97.98% for copy-inclusive occurrences. These sensitivity outputs are aggregate-only and do not establish that lexical changes are caused by reuse or repository concentration. Step 7 is complete. Step 8 is documented below.

## Step 8 - synthesis and limitations

The finalization script is [scripts/33_e4_finalize.py](../../../scripts/33_e4_finalize.py). It verified all prior completion markers and recorded an aggregate synthesis. The n-gram trend table contains 50,365 early/latest rows, with 48,118 rising and 2,247 falling directions. Across measures, later dated cohorts have longer descriptions and body prose; description TTR declines while body and combined TTR rise slightly; several English style cues become more prevalent; and exact normalized repetition increases for body and combined views. The sensitivity analyses show that denominators and medians change under copy-inclusive weighting, flag exclusions, repository caps, and location strata.

The evidence is therefore mixed and descriptive. It is compatible with some increased formulaicity or reuse, but does not establish phrasing convergence, causality, common authorship, or semantic equivalence. Limitations are the E0-valid dated subset, partial July coverage, English-only cue heuristics, frequency-thresholded n-gram disclosure controls, exact duplicates being narrower than near-duplicate boilerplate, repository concentration, sensitivity-dependent denominators, and multiple-measure interpretation. E4-r01-primary is complete. Any E6 rerun must use a distinct run ID and preserve the primary representation and versioned normalization.
