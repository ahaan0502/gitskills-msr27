#!/usr/bin/env python3
"""E4-r01 Step 3: validate text views, language labels, and normalization."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from gitskills.config import OUT_DIR, RAW_DIR
from gitskills.phrasing import PHRASING_VERSION, text_stats, tokenize


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--skills", type=Path, default=OUT_DIR / "skills.parquet")
    ap.add_argument("--flags", type=Path, default=OUT_DIR / "skills_flags.parquet")
    ap.add_argument("--language", type=Path, default=OUT_DIR / "e1_language.parquet")
    ap.add_argument("--features", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--sample-size", type=int, default=200)
    args = ap.parse_args()
    features = args.features or OUT_DIR / "runs" / args.run_id / "phrasing_features.parquet"
    out_dir = args.out_dir or OUT_DIR / "runs" / args.run_id / "step3_text_validation"
    out_dir.mkdir(parents=True, exist_ok=True)
    f = str(features).replace("\\", "/")
    skills = str(args.skills).replace("\\", "/")
    flags = str(args.flags).replace("\\", "/")
    language = str(args.language).replace("\\", "/")
    raw = str(args.raw / "artifacts" / "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=false")

    feature_columns = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{f}')").df().column_name.tolist()
    forbidden = [column for column in feature_columns if column.endswith("_tokens") or column in {"description_text", "body_text", "normalized_description", "normalized_body"}]
    checks = [
        ("feature_rows", f"SELECT COUNT(*) FROM read_parquet('{f}')", 1_877_981),
        ("feature_distinct_file_sha", f"SELECT COUNT(DISTINCT file_sha) FROM read_parquet('{f}')", 1_877_981),
        ("feature_version_rows", f"SELECT COUNT(*) FROM read_parquet('{f}') WHERE phrasing_version = '{PHRASING_VERSION}'", 1_877_981),
        ("skills_rows", f"SELECT COUNT(*) FROM read_parquet('{skills}')", 1_877_981),
        ("language_rows", f"SELECT COUNT(*) FROM read_parquet('{language}')", 1_877_981),
    ]
    metric_rows = []
    for name, query, expected in checks:
        value = int(con.execute(query).fetchone()[0])
        metric_rows.append({"check": name, "observed": value, "expected": expected, "passed": value == expected})

    joined = f"""
      WITH sample_ids AS (
        SELECT file_sha FROM read_parquet('{f}')
        ORDER BY md5(file_sha)
        LIMIT {args.sample_size}
      )
      SELECT p.file_sha, p.description_token_count, p.description_type_count, p.description_ttr,
             p.body_token_count, p.body_type_count, p.body_ttr,
             p.description_language, p.body_language, p.description_status, p.body_status,
             p.parse_error_present,
             s.fm_description, s.body_prose, s.parse_error,
             l.description_language AS expected_description_language,
             l.body_language AS expected_body_language,
             l.description_status AS expected_description_status,
             l.body_status AS expected_body_status,
             CASE WHEN TRY_CAST(a.first_commit_at AS TIMESTAMP)
                        BETWEEN TIMESTAMP '2025-10-01' AND TIMESTAMP '2026-07-31 23:59:59'
                  THEN strftime(TRY_CAST(a.first_commit_at AS TIMESTAMP), '%Y-%m')
                  ELSE 'other_or_undated' END AS expected_cohort,
             COALESCE(a.location_class, 'unknown') AS expected_location,
             f.catalog_flag AS expected_catalog_flag, f.template_flag AS expected_template_flag,
             f.bulk_repo_flag AS expected_bulk_repo_flag, f.repo_rank AS expected_repo_rank
      FROM sample_ids ids
      JOIN read_parquet('{f}') p USING (file_sha)
      JOIN read_parquet('{skills}') s USING (file_sha)
      JOIN read_parquet('{language}') l USING (file_sha)
      JOIN read_parquet('{raw}') a USING (file_sha)
      JOIN read_parquet('{flags}') f USING (file_sha)
      WHERE a.dedup_primary = 1
    """
    sample = con.execute(joined).df()
    recomputed = []
    def same_nullable(left: object, right: object) -> bool:
        left_missing = pd.isna(left)
        right_missing = pd.isna(right)
        return bool(left_missing and right_missing) or (not left_missing and not right_missing and left == right)

    for index, row in sample.iterrows():
        desc_tokens = tokenize(row.fm_description) if row.expected_description_status not in {"excluded_parse_error", "excluded_structural"} else []
        body_tokens = tokenize(row.body_prose) if row.expected_body_status not in {"excluded_parse_error", "excluded_structural"} else []
        dc, dt, dttr = text_stats(desc_tokens)
        bc, bt, bttr = text_stats(body_tokens)
        recomputed.append({
            "sample_ordinal": index + 1,
            "description_counts_match": dc == row.description_token_count and dt == row.description_type_count and ((pd.isna(row.description_ttr) and dttr is None) or abs(float(row.description_ttr) - float(dttr or 0)) < 1e-12),
            "body_counts_match": bc == row.body_token_count and bt == row.body_type_count and ((pd.isna(row.body_ttr) and bttr is None) or abs(float(row.body_ttr) - float(bttr or 0)) < 1e-12),
            "description_language_match": same_nullable(row.description_language, row.expected_description_language),
            "body_language_match": same_nullable(row.body_language, row.expected_body_language),
            "description_status_match": row.description_status == row.expected_description_status,
            "body_status_match": row.body_status == row.expected_body_status,
            "parse_error_match": bool(row.parse_error_present) == bool(pd.notna(row.parse_error) and str(row.parse_error) != ""),
        })
    sample_df = pd.DataFrame(recomputed)
    for column in sample_df.columns:
        if column != "sample_ordinal":
            metric_rows.append({"check": f"sample_{column}", "observed": int(sample_df[column].sum()), "expected": len(sample_df), "passed": bool(sample_df[column].all())})

    # Full-table metadata equality checks, aggregate only.
    full_checks = con.execute(f"""
      SELECT
        COUNT(*) FILTER (WHERE p.description_language IS NOT DISTINCT FROM l.description_language)::BIGINT AS description_language_match,
        COUNT(*) FILTER (WHERE p.body_language IS NOT DISTINCT FROM l.body_language)::BIGINT AS body_language_match,
        COUNT(*) FILTER (WHERE p.description_status = l.description_status)::BIGINT AS description_status_match,
        COUNT(*) FILTER (WHERE p.body_status = l.body_status)::BIGINT AS body_status_match,
        COUNT(*) FILTER (WHERE p.parse_error_present = (s.parse_error IS NOT NULL AND s.parse_error <> ''))::BIGINT AS parse_error_match,
        COUNT(*)::BIGINT AS n
      FROM read_parquet('{f}') p
      JOIN read_parquet('{skills}') s USING (file_sha)
      JOIN read_parquet('{language}') l USING (file_sha)
    """).fetchone()
    for name, value in zip(("full_description_language_match", "full_body_language_match", "full_description_status_match", "full_body_status_match", "full_parse_error_match"), full_checks[:-1]):
        metric_rows.append({"check": name, "observed": int(value), "expected": int(full_checks[-1]), "passed": int(value) == int(full_checks[-1])})
    metric_rows.append({"check": "no_raw_or_token_array_columns", "observed": len(forbidden), "expected": 0, "passed": not forbidden})
    metrics = pd.DataFrame(metric_rows)
    metrics.to_csv(out_dir / "metrics.csv", index=False)
    sample_df.to_csv(out_dir / "sample_validation.csv", index=False)
    summary = {
        "run_id": args.run_id,
        "phrasing_version": PHRASING_VERSION,
        "sample_size": len(sample_df),
        "feature_columns": feature_columns,
        "forbidden_columns": forbidden,
        "all_checks_passed": bool(metrics.passed.all()),
        "outputs": ["metrics.csv", "sample_validation.csv"],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(metrics.to_string(index=False))
    con.close()
    if not summary["all_checks_passed"]:
        raise SystemExit("E4 text-feature validation failed")


if __name__ == "__main__":
    main()
