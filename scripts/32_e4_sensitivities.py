#!/usr/bin/env python3
"""E4-r01 Step 7: reuse and repository sensitivities for phrasing metrics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from gitskills.config import OUT_DIR, RAW_DIR


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--features", type=Path, default=None)
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--repo-cap", type=int, default=50)
    args = ap.parse_args()
    if args.repo_cap < 1:
        raise SystemExit("--repo-cap must be positive")
    features = args.features or OUT_DIR / "runs" / args.run_id / "phrasing_features.parquet"
    out = args.out_dir or OUT_DIR / "runs" / args.run_id / "step7_sensitivities"
    out.mkdir(parents=True, exist_ok=True)
    feature_path = str(features).replace("\\", "/")
    artifact_path = str(args.raw / "artifacts" / "*.parquet").replace("\\", "/")
    cohort_sql = "(" + ",".join("'" + c + "'" for c in COHORTS) + ")"

    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"CREATE OR REPLACE TEMP VIEW reps AS SELECT * FROM read_parquet('{feature_path}') WHERE cohort IN {cohort_sql}")
    con.execute(f"""
      CREATE OR REPLACE TEMP VIEW occurrences AS
      SELECT a.file_sha, r.cohort, r.location_class, r.catalog_flag, r.template_flag,
             r.bulk_repo_flag, r.repo_rank, r.description_language, r.body_language,
             r.description_status, r.body_status, r.description_token_count,
             r.description_ttr, r.body_token_count, r.body_ttr
      FROM read_parquet('{artifact_path}') a JOIN reps r USING (file_sha)
    """)
    populations = [
        ("distinct_primary", "reps"),
        ("distinct_exclude_catalog", "(SELECT * FROM reps WHERE NOT catalog_flag)"),
        ("distinct_exclude_template", "(SELECT * FROM reps WHERE NOT template_flag)"),
        ("distinct_exclude_bulk", "(SELECT * FROM reps WHERE NOT bulk_repo_flag)"),
        ("distinct_exclude_catalog_template_bulk", "(SELECT * FROM reps WHERE NOT catalog_flag AND NOT template_flag AND NOT bulk_repo_flag)"),
        (f"distinct_repo_cap_{args.repo_cap}", f"(SELECT * FROM reps WHERE repo_rank <= {args.repo_cap})"),
        ("copy_inclusive_occurrences", "occurrences"),
    ]

    select_metrics = """
      COUNT(*)::BIGINT AS n_units,
      COUNT(DISTINCT file_sha)::BIGINT AS n_distinct_contents,
      MEDIAN(description_token_count) AS description_tokens_median,
      MEDIAN(body_token_count) AS body_tokens_median,
      MEDIAN(description_ttr) AS description_ttr_median,
      MEDIAN(body_ttr) AS body_ttr_median,
      AVG((description_status = 'detected' AND body_status = 'detected' AND description_language = body_language)::DOUBLE) AS description_body_language_agreement
    """
    overall = []
    cohort = []
    for name, relation in populations:
        overall.append(con.execute(f"SELECT '{name}' AS sensitivity, {select_metrics} FROM {relation}").df())
        cohort.append(con.execute(f"SELECT cohort, '{name}' AS sensitivity, {select_metrics} FROM {relation} GROUP BY cohort ORDER BY cohort").df())
    con.execute(f"""COPY (SELECT * FROM (VALUES {','.join(['(?)' for _ in []])})) TO '{str(out / 'unused.csv').replace(chr(92), '/')}' (FORMAT CSV)""") if False else None
    import pandas as pd
    pd.concat(overall, ignore_index=True).to_csv(out / "sensitivity_overall.csv", index=False)
    pd.concat(cohort, ignore_index=True).to_csv(out / "sensitivity_cohort.csv", index=False)

    locations = con.execute(f"""
      SELECT location_class, COUNT(*)::BIGINT AS n_units, COUNT(DISTINCT file_sha)::BIGINT AS n_distinct_contents,
             MEDIAN(description_token_count) AS description_tokens_median,
             MEDIAN(body_token_count) AS body_tokens_median,
             MEDIAN(description_ttr) AS description_ttr_median,
             MEDIAN(body_ttr) AS body_ttr_median
      FROM reps GROUP BY location_class ORDER BY n_units DESC, location_class
    """).df()
    locations.to_csv(out / "location_strata.csv", index=False)

    agreement = con.execute(f"""
      SELECT 'distinct_primary' AS sensitivity, COUNT(*)::BIGINT AS n_units,
             COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected')::BIGINT AS both_detected,
             COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected' AND description_language = body_language)::BIGINT AS agreed,
             ROUND(COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected' AND description_language = body_language)::DOUBLE / NULLIF(COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected'), 0), 8) AS agreement_rate
      FROM reps
      UNION ALL
      SELECT 'copy_inclusive_occurrences', COUNT(*)::BIGINT,
             COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected')::BIGINT,
             COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected' AND description_language = body_language)::BIGINT,
             ROUND(COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected' AND description_language = body_language)::DOUBLE / NULLIF(COUNT(*) FILTER (WHERE description_status = 'detected' AND body_status = 'detected'), 0), 8)
      FROM occurrences
    """).df()
    agreement.to_csv(out / "language_agreement.csv", index=False)
    summary = {"run_id": args.run_id, "status": "complete", "repo_cap": args.repo_cap, "cohorts": COHORTS, "populations": [name for name, _ in populations], "copy_inclusive_definition": "all artifact rows joined to one phrasing feature row per file_sha; cohort and flags come from the representative", "outputs": ["sensitivity_overall.csv", "sensitivity_cohort.csv", "location_strata.csv", "language_agreement.csv"]}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    con.close()


if __name__ == "__main__":
    main()
