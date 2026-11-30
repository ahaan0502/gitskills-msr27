#!/usr/bin/env python3
"""E6 Step 4: language-only reruns of E3, E4, and E5."""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


def marker(run_id: str, out: Path, rows: int, outputs: list[str]) -> None:
    (out / "summary.json").write_text(json.dumps({"run_id": run_id, "status": "complete", "rows": rows, "outputs": outputs, "language_contract": "E1 language labels; unknowns explicit; no silent translation or pooling"}, indent=2) + "\n", encoding="utf-8")
    (out / "complete.json").write_text(json.dumps({"run_id": run_id, "status": "complete", "step": 4}) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E6-r01-integration")
    ap.add_argument("--join", type=Path, default=None)
    ap.add_argument("--out-root", type=Path, default=None)
    ap.add_argument("--batch-rows", type=int, default=10000)
    args = ap.parse_args()
    root = args.out_root or Path("outputs") / "runs"
    join = args.join or Path("outputs") / "runs" / args.run_id / "step2_join_audit" / "e6_representative_join.parquet"
    j = str(join).replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=4")
    e3 = str(Path("outputs/runs/E3-r01-primary/structural_features.parquet")).replace("\\", "/")
    e4 = str(Path("outputs/runs/E4-r01-primary/phrasing_features.parquet")).replace("\\", "/")
    e3_out = root / "E3-r03-e6-language"; e3_out.mkdir(parents=True, exist_ok=True)
    e4_out = root / "E4-r03-e6-language"; e4_out.mkdir(parents=True, exist_ok=True)
    e5_out = root / "E5-r03-e6-language"; e5_out.mkdir(parents=True, exist_ok=True)
    e3_query = f"""
      SELECT j.cohort, COALESCE(j.body_language, 'unknown') AS language_class, COUNT(*)::BIGINT AS n,
             AVG(s.body_chars) AS mean_body_chars, AVG(s.body_words) AS mean_body_words,
             AVG(s.n_headings) AS mean_headings, AVG(s.n_code_blocks) AS mean_code_blocks,
             COUNT(*) FILTER (WHERE s.structure_status = 'ok')::BIGINT AS structure_ok
      FROM read_parquet('{j}') j JOIN read_parquet('{e3}') s USING (file_sha)
      WHERE j.cohort IS NOT NULL
      GROUP BY j.cohort, language_class
    """
    e3_rows = [dict(zip(["cohort", "language_class", "n", "mean_body_chars", "mean_body_words", "mean_headings", "mean_code_blocks", "structure_ok"], row)) for row in con.execute(e3_query).fetchall()]
    pq.write_table(pa.Table.from_pylist(e3_rows), e3_out / "structural_language_summary.parquet", compression="zstd")
    marker("E3-r03-e6-language", e3_out, len(e3_rows), ["structural_language_summary.parquet"])

    e4_rows: list[dict[str, object]] = []
    for field, label in (("body_language", "body_language"), ("description_language", "description_language")):
        query = f"""
          SELECT j.cohort, '{label}' AS language_dimension, COALESCE(j.{field}, 'unknown') AS language_class,
                 COUNT(*)::BIGINT AS n, AVG(p.description_token_count) AS mean_description_tokens,
                 AVG(p.body_token_count) AS mean_body_tokens, AVG(p.description_ttr) AS mean_description_ttr,
                 AVG(p.body_ttr) AS mean_body_ttr,
                 COUNT(*) FILTER (WHERE p.description_status = 'ok')::BIGINT AS description_ok,
                 COUNT(*) FILTER (WHERE p.body_status = 'ok')::BIGINT AS body_ok
          FROM read_parquet('{j}') j JOIN read_parquet('{e4}') p USING (file_sha)
          WHERE j.cohort IS NOT NULL
          GROUP BY j.cohort, language_dimension, language_class
        """
        e4_rows.extend(dict(zip(["cohort", "language_dimension", "language_class", "n", "mean_description_tokens", "mean_body_tokens", "mean_description_ttr", "mean_body_ttr", "description_ok", "body_ok"], row)) for row in con.execute(query).fetchall())
    pq.write_table(pa.Table.from_pylist(e4_rows), e4_out / "phrasing_language_summary.parquet", compression="zstd")
    marker("E4-r03-e6-language", e4_out, len(e4_rows), ["phrasing_language_summary.parquet"])

    centers = np.load(Path("outputs/runs/E5-r01-primary/step5_clusters/primary_k64_seed17_centers.npz"))["centers"].astype(np.float32)
    e5 = str(Path("outputs/runs/E5-r01-primary/embeddings_body_prose.parquet")).replace("\\", "/")
    counts: dict[tuple[str, str, int], int] = defaultdict(int); denominators: dict[tuple[str, str], int] = defaultdict(int)
    reader = con.sql(f"""
      SELECT j.cohort, COALESCE(j.body_language, 'unknown') AS language_class, e.embedding
      FROM read_parquet('{j}') j JOIN read_parquet('{e5}') e USING (file_sha)
      WHERE j.cohort IS NOT NULL AND e.embedding IS NOT NULL
    """).fetch_record_batch(rows_per_batch=args.batch_rows)
    for batch in reader:
        data = batch.to_pydict(); vectors = np.asarray(data["embedding"], dtype=np.float32); labels = np.argmax(vectors @ centers.T, axis=1)
        for i, label in enumerate(labels.tolist()):
            key = (data["cohort"][i], data["language_class"][i]); counts[(key[0], key[1], int(label))] += 1; denominators[key] += 1
    e5_rows: list[dict[str, object]] = []
    for key, denominator in sorted(denominators.items()):
        cohort, language = key; values = np.asarray([counts.get((cohort, language, cluster), 0) for cluster in range(64)], dtype=np.float64); shares = values[values > 0] / denominator; entropy = float(-np.sum(shares * np.log(shares)))
        e5_rows.append({"cohort": cohort, "language_class": language, "n": denominator, "entropy": entropy, "normalized_entropy": entropy / math.log(64), "effective_cluster_count": math.exp(entropy), "clusters_for_80pct": int(np.searchsorted(np.cumsum(np.sort(shares)[::-1]), 0.8) + 1)})
    pq.write_table(pa.Table.from_pylist(e5_rows), e5_out / "semantic_language_summary.parquet", compression="zstd")
    marker("E5-r03-e6-language", e5_out, len(e5_rows), ["semantic_language_summary.parquet"])
    con.close()
    print(json.dumps({"status": "complete", "runs": ["E3-r03-e6-language", "E4-r03-e6-language", "E5-r03-e6-language"], "e3_rows": len(e3_rows), "e4_rows": len(e4_rows), "e5_rows": len(e5_rows)}, indent=2))


if __name__ == "__main__":
    main()
