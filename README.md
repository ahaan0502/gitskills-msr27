# GitSkills MSR 2027 Mining Challenge

CS 520 project repository for studying agent skill files mined from GitHub. The project uses the GitSkills dataset and follows the staged experiment plan in the project-plan PDF. The repository contains code and pushable documentation; the dataset and large generated artifacts are downloaded locally and ignored. Documentation and visualizations can be found [here](https://ahaan0502.github.io/gitskills-msr27/).

## Project goals

The project aims to build a reproducible empirical account of agent skills as software artifacts. The planned analysis examines how skills are authored and organized, how they vary across repositories and time, how often they are copied or templated, what languages they use, and how their wording, structure, semantics, and repository integration can be studied without conflating duplicate occurrences with distinct content.

The workflow is deliberately staged:

- E0 establishes the dataset snapshot, parser parity, date-coverage audit, distinct-content table, and reusable repository/content signals.
- E1 measures the natural-language distribution of descriptions, body prose, and paragraphs, including cohort, copy-frequency, and repository-flag sensitivities.
- E2 estimates explicit agent authorship and maintenance signals, separately for creation and later observed events, with history-coverage and repository-concentration sensitivities.
- E3, E4, and E5 primary analyses are complete; E6 is complete as the project-plan integration analysis with stratified E3-E5 reruns and cohort regressions.

An aggregate-only interactive results explorer is available at [the D3 visualization site](docs/visualizations/index.html) and is designed for GitHub Pages hosting.

## Research questions

The project plan is organized around these questions:

1. What kinds of agent skills are present in the GitSkills corpus, and how are they distributed across repositories and time?
2. How much of the observed corpus is distinct content versus copied, templated, catalog-like, or bulk-repository content?
3. What languages appear in skill descriptions and bodies, and do language shares change across the dated cohorts?
4. Do descriptions and body prose use the same language, and how often is skill content mixed-language?
5. How do skills vary in their structure, wording, and semantic content, and what forms of convergence or reuse can be measured?
6. What lower-bound share of distinct skills shows explicit agent involvement at creation or maintenance, and how sensitive is that result to incomplete history and repository concentration?
7. How are skills integrated into repositories and agent workflows, and what repository context is associated with their distribution or evolution?

The exact hypotheses, operational definitions, and scope limits for each experiment are documented in [docs/experiments](docs/experiments/). Measured results are documented in [docs/results](docs/results/).

## Dataset

- Dataset: GitSkills, a corpus of agent `SKILL.md` files mined from GitHub.
- Dataset mirror: `mvaccargiu/gitskills` on Hugging Face.
- Snapshot used here: revision `ebab17454a7c236f8f26b183567f1a126f42e3f8`.
- Local sample: a public SQLite sample used for fast development and parser validation.
- Full tables used in E0: `artifacts`, `repos`, and `mining_runs`; `artifact_siblings` was skipped for the full download at this stage.
- Primary E0/E1 unit: representative distinct contents (`dedup_primary = 1`), identified by `file_sha`.

The full snapshot contains about 1.88 million representative contents. Only representative rows have text and commit history. Date history is uneven across location classes, so dated cohort analyses are reported as a restricted population rather than as a complete census.

## Technology and libraries

The pipeline uses:

- Python 3.12 or newer.
- DuckDB for streaming Parquet queries, joins, aggregation, and memory-bounded processing.
- PyArrow for Parquet input/output and streaming batch operations.
- pandas for compact tabular summaries and validation tables.
- PyYAML for front-matter parsing.
- markdown-it-py for Markdown block parsing and paragraph reconstruction.
- lingua-language-detector 2.2.0 for multilingual detection in E1, using bundled models and 75 supported languages.
- huggingface_hub for downloading the pinned dataset mirror.
- sentence-transformers and scikit-learn for E5 embeddings and clustering.
- matplotlib for the report figures.
- pytest for parser and regression tests.
- Standard-library multiprocessing support for large representative-level parsing.

## Repository tools and pipeline

Important scripts include:

- `scripts/00_download.py` - downloads the pinned Hugging Face tables and records the revision.
- `scripts/00b_sample_to_parquet.py` - converts the SQLite sample into the mirror's per-table Parquet layout.
- `scripts/01_date_audit.py` - runs E0 Gate A date coverage and cohort audits.
- `scripts/02_build_skills.py` - parses one representative per distinct content hash into the derived skills table.
- `scripts/03_flags.py` - creates separate catalog, template, bulk-repository, and deterministic repository-rank signals.
- `scripts/04_validate_parser.py` - compares parser output against the dataset's own parsed fields.
- `scripts/05_e1_detect_language.py` - detects description, body, and paragraph languages.
- `scripts/06_e1_overall_language.py` - computes overall language shares.
- `scripts/07_e1_cohort_language.py` - computes cohort-by-language shares.
- `scripts/08_e1_description_body_agreement.py` - computes agreement and the description/body matrix.
- `scripts/09_e1_sensitivities.py` - computes copy-inclusive and E0-flag sensitivity analyses.
- `scripts/10_e1_validate_detector.py` - creates and scores the stratified reference-label validation sample.
- `scripts/11_e2_history_inventory.py` - inventories history availability and metadata fields for E2.
- `scripts/12_e2_build_evidence.py` - builds anonymized first/last authorship evidence.
- `scripts/13_e2_classify_outcomes.py` - creates representative-level explicit-marker outcomes.
- `scripts/14_e2_marker_validation_sample.py` and `scripts/15_e2_review_labels.py` - create and review the anonymized E2 validation sample.
- `scripts/16_e2_estimate_shares.py` - computes creation and maintenance shares by required strata.
- `scripts/17_e2_robustness.py` and `scripts/18_e2_finalize.py` - run E2 sensitivities and write the final range/limitation inventory.

The parser implementation is in `src/gitskills/parse.py`, configuration is in `src/gitskills/config.py`, and parser tests are in `tests/test_parse.py`.

## Documentation and experiment status

| Experiment | Status | Documentation |
| --- | --- | --- |
| E0 - data preparation | Complete | [methodology](docs/experiments/E0.md), [results](docs/results/E0-results.md) |
| E1 - natural-language distribution | Complete | [methodology](docs/experiments/E1.md), [results](docs/results/E1-results.md) |
| E2 - agent authorship and maintenance | Complete with empirical-upper-bound limitation | [methodology](docs/experiments/E2.md), [results](docs/results/E2-results.md) |
| E3 | Complete | [methodology](docs/experiments/E3.md), [results](docs/results/E3-results.md) |
| E4 | Complete | [methodology](docs/experiments/E4.md), [results](docs/results/E4-results.md) |
| E5 | Primary body-prose analysis complete; deferred sensitivities documented | [methodology](docs/experiments/E5.md), [results](docs/results/E5-results.md) |
| E6 | Complete; E5 copy-inclusive vector sensitivity deferred and documented | [methodology](docs/experiments/E6.md), [results](docs/results/E6-results.md) |

## Setup and reproducibility

Run every command from the repository root, and leave the output paths at their defaults: later scripts read earlier outputs from `outputs/`.

### 1. Install

Python 3.12 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

### 2. Rebuild the report figures without the dataset

The aggregate results are committed in `docs/visualizations/data/figures.json`, so both report figures can be rebuilt straight after installing:

```bash
python docs/report/make_figures.py        # writes docs/report/figures/*.pdf
```

### 3. Download the data

This downloads the exact dataset snapshot used in the report into `data/raw/`. Without `--revision`, the script fetches the newest version instead.

```bash
python scripts/00_download.py --revision ebab17454a7c236f8f26b183567f1a126f42e3f8
```

### 4. Run the full pipeline

Run the experiments in order. E5 is the slowest: embedding all skills took about 3.8 hours on a CPU.

```bash
# E0: data preparation
python scripts/01_date_audit.py --out outputs/date_audit_full
python scripts/02_build_skills.py --workers 1 --batch-size 2000
python scripts/03_flags.py
python scripts/04_validate_parser.py

# E1: language
python scripts/05_e1_detect_language.py
python scripts/06_e1_overall_language.py
python scripts/07_e1_cohort_language.py
python scripts/08_e1_description_body_agreement.py
python scripts/09_e1_sensitivities.py
python scripts/10_e1_validate_detector.py --per-cell 1
python scripts/10_e1_validate_detector.py --apply-reference-labels
python scripts/10_e1_validate_detector.py --score

# E2: agent authorship
python scripts/11_e2_history_inventory.py
python scripts/12_e2_build_evidence.py
python scripts/13_e2_classify_outcomes.py
python scripts/14_e2_marker_validation_sample.py
python scripts/15_e2_review_labels.py
python scripts/16_e2_estimate_shares.py
python scripts/17_e2_robustness.py
python scripts/18_e2_finalize.py

# E3: structure
python scripts/19_e3_input_inventory.py
python scripts/20_e3_build_structure.py
python scripts/21_e3_validate_structure.py
python scripts/22_e3_overall_structure.py
python scripts/23_e3_cohort_structure.py
python scripts/24_e3_robustness.py
python scripts/25_e3_concentration_similarity.py --sample-per-cohort 100

# E4: phrasing
python scripts/26_e4_input_inventory.py
python scripts/27_e4_build_text_features.py
python scripts/28_e4_validate_text_features.py
python scripts/29_e4_overall_lexical.py
python scripts/30_e4_cohort_ngrams.py
python scripts/31_e4_style_boilerplate.py
python scripts/32_e4_sensitivities.py
python scripts/33_e4_finalize.py

# E5: topics (use --device cuda if a GPU is available)
python scripts/34_e5_input_inventory.py
python scripts/35_e5_validate_embedding.py
python scripts/40_e5_build_embeddings_gpu_resumable.py --device cpu --torch-threads 8 \
  --input-dir outputs/runs/E4-r01-primary/phrasing_input_shards \
  --out outputs/runs/E5-r01-primary/embeddings_body_prose.parquet
python scripts/42_e5_validate_embeddings.py
python scripts/43_e5_fit_clusters.py
python scripts/44_e5_cohort_diversity.py
python scripts/45_e5_topic_growth_sensitivities.py
python scripts/46_e5_synthesize.py

# E6: integration
python scripts/47_e6_freeze_inputs.py
python scripts/48_e6_join_audit.py
python scripts/49_e6_authorship_reruns.py
python scripts/50_e6_language_reruns.py
python scripts/51_e6_joint_regressions.py
python scripts/52_e6_robustness.py
python scripts/53_e6_integrate.py
python scripts/54_e6_validate_compile.py

# Collect the aggregate results, then rebuild the report figures
python scripts/55_build_visualization_data.py
python docs/report/make_figures.py
```

If the embedding step (script 40) is interrupted, run the same command again: it skips the shards that already finished. Scripts 36-39 and 41 are earlier embedding attempts, benchmarks and a Windows helper, and are not needed.

### 5. Where each report table and figure comes from

In the table below, `E3/`, `E4/` and `E5/` are short for `outputs/runs/E3-r01-primary/`, `outputs/runs/E4-r01-primary/` and `outputs/runs/E5-r01-primary/`.

| Report item | Scripts | Output to check |
| --- | --- | --- |
| Table 1: experiments and data points | 01-05, 12-13, 20, 27, 43, 45, 51 | Row counts reported by each experiment, summarized in [docs/results](docs/results/) |
| Table 2: language shares | 05, 06 | `outputs/e1_overall_language_shares.csv` |
| Table 3: cohort trends, structure rows | 20, 23, 25 | `E3/step5_cohort_structure/`, `E3/step7_concentration_similarity/cohort_concentration.csv` |
| Table 3: cohort trends, phrasing rows | 27, 29, 30, 31 | `E4/step5_cohort_ngrams/cohort_lexical_summary.csv`, `E4/step6_style_boilerplate/` |
| Table 3: cohort trends, semantics rows | 40, 43, 44 | `E5/step6_cohort_diversity/` |
| Table 4: E6 regressions | 48, 51, 53 | `outputs/runs/E6-r01-integration/step7_integration/summary.json` (terms), `summary.json` in each `outputs/runs/E*-r04-e6-joint/` (model fit) |
| Figure 1: structure by cohort | 23, 25, 55, `make_figures.py` | `docs/report/figures/fig_structure.pdf` |
| Figure 2: style, semantics and agent markers | 16, 18, 31, 44, 55, `make_figures.py` | `docs/report/figures/fig_trends.pdf` |

Most of the values in Tables 2-4 can also be checked without running the pipeline, in `docs/visualizations/data/figures.json`. Methods and full results for each experiment are in [docs/experiments](docs/experiments/) and [docs/results](docs/results/). Generated files under `data/` and `outputs/` are intentionally not committed.

## Data, licensing, and anonymity safeguards

- Never commit anything under `data/` or `outputs/`, including Parquet, SQLite, ZIP, or other generated database files.
- The raw dataset's origin-repository licenses apply to downloaded content.
- Do not add author, contributor, repository-owner, or other identifying names to the double-anonymous repository or paper materials.
- Keep exact dataset revisions and methodological decisions in committed documentation so results remain reproducible without committing the data itself.
