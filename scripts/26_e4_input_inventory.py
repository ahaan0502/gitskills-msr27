#!/usr/bin/env python3
"""E4-r01 Step 1: freeze phrasing-analysis inputs and denominators."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from gitskills.config import OUT_DIR, RAW_DIR


COHORT_START = "2025-10-01"
COHORT_END = "2026-07-31 23:59:59"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--skills", type=Path, default=OUT_DIR / "skills.parquet")
    ap.add_argument("--flags", type=Path, default=OUT_DIR / "skills_flags.parquet")
    ap.add_argument("--language", type=Path, default=OUT_DIR / "e1_language.parquet")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out_dir = args.out_dir or OUT_DIR / "runs" / args.run_id / "step1_input_inventory"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = str(args.raw / "artifacts" / "*.parquet").replace("\\", "/")
    skills = str(args.skills).replace("\\", "/")
    flags = str(args.flags).replace("\\", "/")
    language = str(args.language).replace("\\", "/")

    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=false")
    schema = {
        "run_id": args.run_id,
        "skills_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{skills}')").df().column_name.tolist(),
        "flags_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{flags}')").df().column_name.tolist(),
        "language_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{language}')").df().column_name.tolist(),
        "artifact_fields": con.execute(f"DESCRIBE SELECT * FROM read_parquet('{raw}')").df().column_name.tolist(),
    }
    (out_dir / "schema.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")

    metrics = con.execute(f"""
      SELECT 'skills_rows' AS metric, COUNT(*)::BIGINT AS value FROM read_parquet('{skills}')
      UNION ALL SELECT 'skills_distinct_file_sha', COUNT(DISTINCT file_sha)::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'artifact_representatives', COUNT(*) FILTER (WHERE dedup_primary = 1)::BIGINT FROM read_parquet('{raw}')
      UNION ALL SELECT 'artifact_occurrences', COUNT(*)::BIGINT FROM read_parquet('{raw}')
      UNION ALL SELECT 'dated_representatives_e0_window', COUNT(*) FILTER (WHERE dedup_primary = 1 AND TRY_CAST(first_commit_at AS TIMESTAMP) BETWEEN TIMESTAMP '{COHORT_START}' AND TIMESTAMP '{COHORT_END}')::BIGINT FROM read_parquet('{raw}')
      UNION ALL SELECT 'skills_spec_valid', COUNT(*) FILTER (WHERE spec_valid)::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'skills_parse_error', COUNT(*) FILTER (WHERE parse_error IS NOT NULL AND parse_error <> '')::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'skills_empty', COUNT(*) FILTER (WHERE is_empty)::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'skills_symlink_like', COUNT(*) FILTER (WHERE is_symlink_like)::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'description_available', COUNT(*) FILTER (WHERE fm_description IS NOT NULL AND TRIM(fm_description) <> '')::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'body_prose_available', COUNT(*) FILTER (WHERE body_prose IS NOT NULL AND TRIM(body_prose) <> '')::BIGINT FROM read_parquet('{skills}')
      UNION ALL SELECT 'flags_rows', COUNT(*)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'flags_distinct_file_sha', COUNT(DISTINCT file_sha)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'flags_repo_rank_null', COUNT(*) FILTER (WHERE repo_rank IS NULL)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'catalog_flag_true', COUNT(*) FILTER (WHERE catalog_flag)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'template_flag_true', COUNT(*) FILTER (WHERE template_flag)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'bulk_repo_flag_true', COUNT(*) FILTER (WHERE bulk_repo_flag)::BIGINT FROM read_parquet('{flags}')
      UNION ALL SELECT 'language_rows', COUNT(*)::BIGINT FROM read_parquet('{language}')
      UNION ALL SELECT 'language_distinct_file_sha', COUNT(DISTINCT file_sha)::BIGINT FROM read_parquet('{language}')
      UNION ALL SELECT 'description_language_known', COUNT(*) FILTER (WHERE description_language IS NOT NULL)::BIGINT FROM read_parquet('{language}')
      UNION ALL SELECT 'body_language_known', COUNT(*) FILTER (WHERE body_language IS NOT NULL)::BIGINT FROM read_parquet('{language}')
    """).df()
    metrics.to_csv(out_dir / "metrics.csv", index=False)

    con.execute(f"""
      COPY (
        SELECT CASE WHEN TRY_CAST(first_commit_at AS TIMESTAMP)
                          BETWEEN TIMESTAMP '{COHORT_START}' AND TIMESTAMP '{COHORT_END}'
                    THEN strftime(TRY_CAST(first_commit_at AS TIMESTAMP), '%Y-%m')
                    ELSE 'other_or_undated' END AS cohort,
               COUNT(*)::BIGINT AS representatives,
               COUNT(*) FILTER (WHERE first_commit_at IS NOT NULL)::BIGINT AS with_first_commit_at,
               COUNT(*) FILTER (WHERE first_commit_at IS NULL)::BIGINT AS without_first_commit_at
        FROM read_parquet('{raw}')
        WHERE dedup_primary = 1
        GROUP BY 1 ORDER BY 1
      ) TO '{str(out_dir / 'cohort_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)

    con.execute(f"""
      COPY (
        SELECT 'description' AS text_view, description_status AS status,
               COUNT(*)::BIGINT AS n
        FROM read_parquet('{language}') GROUP BY 1, 2
        UNION ALL
        SELECT 'body_prose', body_status, COUNT(*)::BIGINT
        FROM read_parquet('{language}') GROUP BY 1, 2
        ORDER BY 1, n DESC, 2
      ) TO '{str(out_dir / 'language_status_counts.csv').replace(chr(92), '/')}' (FORMAT CSV, HEADER)
    """)
    # Release DuckDB's full-table scan state before writing the final aggregate
    # tables and summary on machines with constrained memory.
    con.close()

    summary = {row.metric: int(row.value) for row in metrics.itertuples()}
    text_views = pd.DataFrame([
        {
            "text_view": "description",
            "n_total": summary["skills_rows"],
            "n_available": summary["description_available"],
            "n_missing": summary["skills_rows"] - summary["description_available"],
            "n_excluded": summary["skills_empty"] + summary["skills_symlink_like"] + summary["skills_parse_error"],
        },
        {
            "text_view": "body_prose",
            "n_total": summary["skills_rows"],
            "n_available": summary["body_prose_available"],
            "n_missing": summary["skills_rows"] - summary["body_prose_available"],
            "n_excluded": summary["skills_empty"] + summary["skills_symlink_like"] + summary["skills_parse_error"],
        },
    ])
    text_views["available_share"] = text_views["n_available"] / text_views["n_total"]
    text_views.to_csv(out_dir / "text_view_counts.csv", index=False)
    summary.update({
        "run_id": args.run_id,
        "cohort_window": [COHORT_START, COHORT_END],
        "primary_unit": "one distinct representative file_sha",
        "copy_inclusive_unit": "artifact occurrence, reported separately",
        "language_source": "E1 e1_language.parquet",
        "outputs": ["schema.json", "metrics.csv", "cohort_counts.csv", "language_status_counts.csv", "text_view_counts.csv"],
    })
    summary["e0_window_share_of_representatives"] = summary["dated_representatives_e0_window"] / summary["artifact_representatives"]
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Wrote {out_dir}")


if __name__ == "__main__":
    main()
