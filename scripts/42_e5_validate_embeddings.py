#!/usr/bin/env python3
"""E5 Step 4: aggregate-only validation of the completed embedding table."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb

from gitskills.semantic import EMBEDDING_DIMENSION, EMBEDDING_VERSION


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--embedding", type=Path, default=None)
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    embedding = args.embedding or Path("outputs") / "runs" / args.run_id / "embeddings_body_prose.parquet"
    input_dir = args.input_dir or Path("outputs") / "runs" / "E4-r01-primary" / "phrasing_input_shards"
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step4_embedding_validation"
    out.mkdir(parents=True, exist_ok=True)
    input_glob = str(input_dir / "shard=*" / "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    con.execute("SET threads=4")
    con.execute("SET lambda_syntax='ENABLE_SINGLE_ARROW'")
    emb = str(embedding).replace("\\", "/")
    schema = [row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{emb}')").fetchall()]
    forbidden = sorted(set(schema) & {"body_prose", "fm_description", "description", "text", "raw_text", "body"})
    counts = con.execute(f"""
        SELECT
          COUNT(*)::BIGINT AS embedding_rows,
          COUNT(DISTINCT file_sha)::BIGINT AS embedding_distinct,
          COUNT(*) FILTER (WHERE embedding IS NOT NULL)::BIGINT AS rows_with_embeddings,
          COUNT(*) FILTER (WHERE embedding IS NULL)::BIGINT AS rows_without_embeddings,
          COUNT(*) FILTER (WHERE embedding IS NOT NULL AND list_count(embedding) = {EMBEDDING_DIMENSION})::BIGINT AS correct_dimension_rows,
          COUNT(*) FILTER (WHERE embedding IS NOT NULL AND list_count(embedding) <> {EMBEDDING_DIMENSION})::BIGINT AS incorrect_dimension_rows,
          COUNT(*) FILTER (WHERE embedding IS NOT NULL AND NOT isfinite(list_dot_product(list_transform(embedding, x -> coalesce(x, 0.0)), list_transform(embedding, x -> coalesce(x, 0.0)))))::BIGINT AS nonfinite_norm_rows,
          COUNT(*) FILTER (WHERE embedding IS NOT NULL AND abs(list_dot_product(list_transform(embedding, x -> coalesce(x, 0.0)), list_transform(embedding, x -> coalesce(x, 0.0))) - 1.0) > 0.0001)::BIGINT AS nonunit_rows
        FROM read_parquet('{emb}')
    """).fetchone()
    input_counts = con.execute(f"""
        SELECT COUNT(*)::BIGINT, COUNT(DISTINCT file_sha)::BIGINT,
               COUNT(*) FILTER (WHERE body_prose IS NOT NULL AND TRIM(body_prose) <> '')::BIGINT
        FROM read_parquet('{input_glob}')
    """).fetchone()
    joins = con.execute(f"""
        WITH input AS (SELECT DISTINCT file_sha FROM read_parquet('{input_glob}')),
             output AS (SELECT DISTINCT file_sha FROM read_parquet('{emb}'))
        SELECT
          (SELECT COUNT(*) FROM input) AS input_distinct,
          (SELECT COUNT(*) FROM output) AS output_distinct,
          (SELECT COUNT(*) FROM input i LEFT JOIN output o USING (file_sha) WHERE o.file_sha IS NULL) AS missing_output_keys,
          (SELECT COUNT(*) FROM output o LEFT JOIN input i USING (file_sha) WHERE i.file_sha IS NULL) AS extra_output_keys
    """).fetchone()
    metadata = con.execute(f"""
        SELECT
          COUNT(*) FILTER (WHERE embedding_version = '{EMBEDDING_VERSION}')::BIGINT AS expected_version_rows,
          COUNT(*) FILTER (WHERE embedding_view = 'body_prose')::BIGINT AS body_prose_view_rows,
          COUNT(*) FILTER (WHERE cohort IS NULL)::BIGINT AS missing_cohort_rows,
          COUNT(*) FILTER (WHERE description_language IS NULL)::BIGINT AS unknown_description_language_rows,
          COUNT(*) FILTER (WHERE body_language IS NULL)::BIGINT AS unknown_body_language_rows,
          COUNT(*) FILTER (WHERE body_status IS NULL)::BIGINT AS missing_body_status_rows,
          COUNT(*) FILTER (WHERE location_class IS NULL)::BIGINT AS missing_location_rows
        FROM read_parquet('{emb}')
    """).fetchone()
    con.close()
    result = {
        "run_id": args.run_id,
        "status": "complete",
        "embedding_path": str(embedding),
        "embedding_schema": schema,
        "forbidden_raw_text_columns": forbidden,
        "embedding_rows": counts[0],
        "embedding_distinct": counts[1],
        "rows_with_embeddings": counts[2],
        "rows_without_embeddings": counts[3],
        "correct_dimension_rows": counts[4],
        "incorrect_dimension_rows": counts[5],
        "nonfinite_norm_rows": counts[6],
        "nonunit_rows": counts[7],
        "input_occurrence_rows": input_counts[0],
        "input_distinct": input_counts[1],
        "input_usable_body_rows": input_counts[2],
        "missing_output_keys": joins[2],
        "extra_output_keys": joins[3],
        "expected_version_rows": metadata[0],
        "body_prose_view_rows": metadata[1],
        "missing_cohort_rows": metadata[2],
        "unknown_description_language_rows": metadata[3],
        "unknown_body_language_rows": metadata[4],
        "missing_body_status_rows": metadata[5],
        "missing_location_rows": metadata[6],
        "acceptance": {
            "row_count_matches_input_distinct": counts[1] == input_counts[1],
            "stable_keys": joins[2] == 0 and joins[3] == 0,
            "all_nonnull_vectors_correct_dimension": counts[5] == 0,
            "all_vectors_finite": counts[6] == 0,
            "all_vectors_unit_normalized": counts[7] == 0,
            "all_versions_expected": metadata[0] == counts[0],
            "all_views_body_prose": metadata[1] == counts[0],
            "no_raw_text_columns": not forbidden,
        },
    }
    result["accepted"] = all(result["acceptance"].values())
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["accepted"]:
        raise SystemExit("E5 embedding validation failed")


if __name__ == "__main__":
    main()
