#!/usr/bin/env python3
"""E6 Step 2: build the anonymized representative join and denominator audit."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E6-r01-integration")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step2_join_audit"
    out.mkdir(parents=True, exist_ok=True)
    paths = {
        "skills": Path("outputs/skills.parquet"),
        "flags": Path("outputs/skills_flags.parquet"),
        "e1": Path("outputs/e1_language.parquet"),
        "e2": Path("outputs/e2_authorship_classifications.parquet"),
        "e3": Path("outputs/runs/E3-r01-primary/structural_features.parquet"),
        "e4": Path("outputs/runs/E4-r01-primary/phrasing_features.parquet"),
        "e5": Path("outputs/runs/E5-r01-primary/embeddings_body_prose.parquet"),
    }
    con = duckdb.connect(); con.execute("SET threads=4")
    schemas = {}
    for name, path in paths.items():
        p = str(path).replace("\\", "/")
        schemas[name] = [row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
    (out / "input_schemas.json").write_text(json.dumps(schemas, indent=2) + "\n", encoding="utf-8")
    root = str(paths["skills"]).replace("\\", "/")
    flags = str(paths["flags"]).replace("\\", "/")
    e1 = str(paths["e1"]).replace("\\", "/")
    e2 = str(paths["e2"]).replace("\\", "/")
    e3 = str(paths["e3"]).replace("\\", "/")
    e4 = str(paths["e4"]).replace("\\", "/")
    e5 = str(paths["e5"]).replace("\\", "/")
    join_path = out / "e6_representative_join.parquet"
    temp_path = out / "e6_representative_join.parquet.tmp"
    if temp_path.exists():
        temp_path.unlink()
    con.execute(f"""
        COPY (
          SELECT
            s.file_sha,
            COALESCE(e3.cohort, e4.cohort, e5.cohort) AS cohort,
            f.location_class,
            f.catalog_flag,
            f.template_flag,
            f.bulk_repo_flag,
            f.repo_rank,
            e1.description_language,
            e1.description_status,
            e1.body_language,
            e1.body_status,
            e2.history_quality,
            e2.creation_agent_explicit,
            e2.maintenance_agent_explicit,
            e2.maintenance_agent_any_event,
            e2.authorship_unknown,
            e2.authorship_class_lower,
            e2.authorship_class_expanded,
            e2.authorship_class_upper,
            e2.classification_status,
            e3.structure_status,
            e3.structure_version,
            e4.phrasing_version,
            e4.description_token_count,
            e4.body_token_count,
            e4.description_status AS e4_description_status,
            e4.body_status AS e4_body_status,
            e5.embedding_version,
            e5.embedding_view,
            (e5.embedding IS NOT NULL) AS e5_embedding_available
          FROM read_parquet('{root}') s
          LEFT JOIN read_parquet('{flags}') f USING (file_sha)
          LEFT JOIN read_parquet('{e1}') e1 USING (file_sha)
          LEFT JOIN read_parquet('{e2}') e2 USING (file_sha)
          LEFT JOIN read_parquet('{e3}') e3 USING (file_sha)
          LEFT JOIN read_parquet('{e4}') e4 USING (file_sha)
          LEFT JOIN read_parquet('{e5}') e5 USING (file_sha)
        ) TO '{str(temp_path).replace(chr(92), '/')}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    temp_path.replace(join_path)
    audit = con.execute(f"""
        SELECT
          COUNT(*)::BIGINT AS joined_rows,
          COUNT(DISTINCT file_sha)::BIGINT AS joined_distinct,
          COUNT(*) FILTER (WHERE cohort IS NULL)::BIGINT AS missing_cohort,
          COUNT(*) FILTER (WHERE location_class IS NULL)::BIGINT AS missing_e0_flags,
          COUNT(*) FILTER (WHERE description_language IS NULL AND body_language IS NULL)::BIGINT AS missing_e1,
          COUNT(*) FILTER (WHERE classification_status IS NULL)::BIGINT AS missing_e2,
          COUNT(*) FILTER (WHERE structure_status IS NULL)::BIGINT AS missing_e3,
          COUNT(*) FILTER (WHERE phrasing_version IS NULL)::BIGINT AS missing_e4,
          COUNT(*) FILTER (WHERE embedding_version IS NULL)::BIGINT AS missing_e5
        FROM read_parquet('{str(join_path).replace(chr(92), '/') }')
    """).fetchone()
    result = {
        "run_id": args.run_id,
        "status": "complete",
        "join_path": str(join_path),
        "join_schema": [row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{str(join_path).replace(chr(92), '/') }')").fetchall()],
        "joined_rows": audit[0],
        "joined_distinct": audit[1],
        "missing_cohort": audit[2],
        "missing_e0_flags": audit[3],
        "missing_e1": audit[4],
        "missing_e2": audit[5],
        "missing_e3": audit[6],
        "missing_e4": audit[7],
        "missing_e5": audit[8],
        "one_to_one": audit[0] == audit[1] == 1877981,
        "raw_text_columns_present": False,
    }
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "complete.json").write_text(json.dumps({"run_id": args.run_id, "status": "complete", "step": 2}) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    con.close()


if __name__ == "__main__":
    main()
