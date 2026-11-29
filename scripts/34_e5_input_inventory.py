#!/usr/bin/env python3
"""E5-r01 Step 1: freeze semantic-analysis inputs and denominators."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from gitskills.config import OUT_DIR, RAW_DIR


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]
COHORT_SQL = "(" + ",".join("'" + c + "'" for c in COHORTS) + ")"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--features", type=Path, default=OUT_DIR / "runs" / "E4-r01-primary" / "phrasing_features.parquet")
    ap.add_argument("--flags", type=Path, default=OUT_DIR / "skills_flags.parquet")
    ap.add_argument("--language", type=Path, default=OUT_DIR / "e1_language.parquet")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or OUT_DIR / "runs" / args.run_id / "step1_input_inventory"
    out.mkdir(parents=True, exist_ok=True)
    features = str(args.features).replace("\\", "/")
    flags = str(args.flags).replace("\\", "/")
    language = str(args.language).replace("\\", "/")
    artifacts = str(args.raw / "artifacts" / "*.parquet").replace("\\", "/")

    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=false")
    schema = {
        "phrasing_features_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{features}')").df().column_name.tolist(),
        "flags_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{flags}')").df().column_name.tolist(),
        "language_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{language}')").df().column_name.tolist(),
        "artifact_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{artifacts}')").df().column_name.tolist(),
    }
    (out / "schema.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")

    con.execute(f"CREATE OR REPLACE TEMP VIEW reps AS SELECT * FROM read_parquet('{features}')")
    con.execute(f"CREATE OR REPLACE TEMP VIEW artifacts AS SELECT * FROM read_parquet('{artifacts}')")
    metrics = con.execute(f"""
      SELECT 'representative_rows' AS metric, COUNT(*)::BIGINT AS value FROM reps
      UNION ALL SELECT 'representative_distinct_file_sha', COUNT(DISTINCT file_sha)::BIGINT FROM reps
      UNION ALL SELECT 'dated_representatives', COUNT(*) FILTER (WHERE cohort IN {COHORT_SQL})::BIGINT FROM reps
      UNION ALL SELECT 'usable_body_prose', COUNT(*) FILTER (WHERE body_status NOT IN ('excluded_parse_error', 'excluded_structural') AND body_token_count > 0)::BIGINT FROM reps
      UNION ALL SELECT 'usable_description', COUNT(*) FILTER (WHERE description_status NOT IN ('excluded_parse_error', 'excluded_structural') AND description_token_count > 0)::BIGINT FROM reps
      UNION ALL SELECT 'usable_combined', COUNT(*) FILTER (WHERE (body_token_count + description_token_count) > 0)::BIGINT FROM reps
      UNION ALL SELECT 'body_language_known', COUNT(*) FILTER (WHERE body_language IS NOT NULL)::BIGINT FROM reps
      UNION ALL SELECT 'description_language_known', COUNT(*) FILTER (WHERE description_language IS NOT NULL)::BIGINT FROM reps
      UNION ALL SELECT 'catalog_flag_true', COUNT(*) FILTER (WHERE catalog_flag)::BIGINT FROM reps
      UNION ALL SELECT 'template_flag_true', COUNT(*) FILTER (WHERE template_flag)::BIGINT FROM reps
      UNION ALL SELECT 'bulk_repo_flag_true', COUNT(*) FILTER (WHERE bulk_repo_flag)::BIGINT FROM reps
      UNION ALL SELECT 'repo_rank_null', COUNT(*) FILTER (WHERE repo_rank IS NULL)::BIGINT FROM reps
      UNION ALL SELECT 'repo_cap_50_representatives', COUNT(*) FILTER (WHERE repo_rank <= 50)::BIGINT FROM reps
      UNION ALL SELECT 'artifact_occurrences', COUNT(*)::BIGINT FROM artifacts
      UNION ALL SELECT 'dated_artifact_occurrences', COUNT(*) FILTER (WHERE TRY_CAST(first_commit_at AS TIMESTAMP) BETWEEN TIMESTAMP '2025-10-01' AND TIMESTAMP '2026-07-31 23:59:59')::BIGINT FROM artifacts
    """).df()
    metrics.to_csv(out / "metrics.csv", index=False)

    con.execute(f"""
      COPY (
        SELECT cohort, COUNT(*)::BIGINT AS representatives,
               COUNT(*) FILTER (WHERE body_status NOT IN ('excluded_parse_error', 'excluded_structural') AND body_token_count > 0)::BIGINT AS usable_body,
               COUNT(*) FILTER (WHERE description_status NOT IN ('excluded_parse_error', 'excluded_structural') AND description_token_count > 0)::BIGINT AS usable_description,
               COUNT(*) FILTER (WHERE (body_token_count + description_token_count) > 0)::BIGINT AS usable_combined
        FROM reps WHERE cohort IN {COHORT_SQL}
        GROUP BY cohort ORDER BY cohort
      ) TO '{str(out / 'cohort_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)
    con.execute(f"""
      COPY (
        SELECT 'description' AS text_view, description_status AS status, COUNT(*)::BIGINT AS n
        FROM reps GROUP BY 1, 2
        UNION ALL
        SELECT 'body_prose', body_status, COUNT(*)::BIGINT FROM reps GROUP BY 1, 2
        ORDER BY 1, n DESC, 2
      ) TO '{str(out / 'text_status_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)
    con.execute(f"""
      COPY (
        SELECT 'description' AS text_view, COALESCE(description_language, 'unknown_or_undetermined') AS language, COUNT(*)::BIGINT AS n
        FROM reps GROUP BY 1, 2
        UNION ALL
        SELECT 'body_prose', COALESCE(body_language, 'unknown_or_undetermined'), COUNT(*)::BIGINT FROM reps GROUP BY 1, 2
        ORDER BY 1, n DESC, 2
      ) TO '{str(out / 'language_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)
    con.execute(f"""
      COPY (
        SELECT location_class, COUNT(*)::BIGINT AS representatives,
               COUNT(*) FILTER (WHERE cohort IN {COHORT_SQL})::BIGINT AS dated_representatives,
               COUNT(*) FILTER (WHERE repo_rank <= 50)::BIGINT AS repo_cap_50_representatives
        FROM reps GROUP BY location_class ORDER BY representatives DESC, location_class
      ) TO '{str(out / 'location_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)
    summary = {
        "run_id": args.run_id,
        "status": "complete",
        "cohorts": COHORTS,
        "primary_text_view": "body_prose",
        "equal_cohort_sample_size": 1265,
        "copy_inclusive_definition": "all artifact rows joined to one phrasing feature row per file_sha",
        "outputs": ["schema.json", "metrics.csv", "cohort_counts.csv", "text_status_counts.csv", "language_counts.csv", "location_counts.csv"],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    con.close()


if __name__ == "__main__":
    main()
