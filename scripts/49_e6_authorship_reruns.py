#!/usr/bin/env python3
"""E6 Step 3: authorship-only reruns of E3, E4, and E5."""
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


def class_expressions(prefix: str = "j") -> list[tuple[str, str]]:
    return [
        ("combined_lower", f"{prefix}.authorship_class_lower"),
        ("creation_evidence", f"CASE WHEN {prefix}.creation_agent_explicit THEN 'agent_evidence' WHEN {prefix}.authorship_unknown THEN 'unknown_history' ELSE 'no_explicit_agent_evidence' END"),
        ("maintenance_evidence", f"CASE WHEN {prefix}.maintenance_agent_explicit THEN 'agent_evidence' WHEN {prefix}.authorship_unknown THEN 'unknown_history' ELSE 'no_explicit_agent_evidence' END"),
    ]


def write_marker(run_id: str, out: Path, rows: int, output_names: list[str]) -> None:
    summary = {"run_id": run_id, "status": "complete", "rows": rows, "outputs": output_names, "authorship_contract": "E2 explicit lower-bound evidence; unknown history remains explicit"}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "complete.json").write_text(json.dumps({"run_id": run_id, "status": "complete", "step": 3}) + "\n", encoding="utf-8")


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

    e3_out = root / "E3-r02-e6-authorship"; e3_out.mkdir(parents=True, exist_ok=True)
    e4_out = root / "E4-r02-e6-authorship"; e4_out.mkdir(parents=True, exist_ok=True)
    e5_out = root / "E5-r02-e6-authorship"; e5_out.mkdir(parents=True, exist_ok=True)
    e3 = str(Path("outputs/runs/E3-r01-primary/structural_features.parquet")).replace("\\", "/")
    e4 = str(Path("outputs/runs/E4-r01-primary/phrasing_features.parquet")).replace("\\", "/")
    e3_rows: list[dict[str, object]] = []
    for dimension, expression in class_expressions():
        query = f"""
          SELECT j.cohort, '{dimension}' AS authorship_dimension, {expression} AS authorship_class,
                 COUNT(*)::BIGINT AS n,
                 AVG(s.body_chars) AS mean_body_chars, AVG(s.body_words) AS mean_body_words,
                 AVG(s.n_headings) AS mean_headings, AVG(s.n_code_blocks) AS mean_code_blocks,
                 COUNT(*) FILTER (WHERE s.structure_status = 'ok')::BIGINT AS structure_ok
          FROM read_parquet('{j}') j JOIN read_parquet('{e3}') s USING (file_sha)
          WHERE j.cohort IS NOT NULL
          GROUP BY j.cohort, authorship_dimension, authorship_class
        """
        e3_rows.extend(dict(zip(["cohort", "authorship_dimension", "authorship_class", "n", "mean_body_chars", "mean_body_words", "mean_headings", "mean_code_blocks", "structure_ok"], row)) for row in con.execute(query).fetchall())
    pq.write_table(pa.Table.from_pylist(e3_rows), e3_out / "structural_authorship_summary.parquet", compression="zstd")
    write_marker("E3-r02-e6-authorship", e3_out, len(e3_rows), ["structural_authorship_summary.parquet"])

    e4_rows: list[dict[str, object]] = []
    for dimension, expression in class_expressions():
        query = f"""
          SELECT j.cohort, '{dimension}' AS authorship_dimension, {expression} AS authorship_class,
                 COUNT(*)::BIGINT AS n,
                 AVG(p.description_token_count) AS mean_description_tokens,
                 AVG(p.body_token_count) AS mean_body_tokens,
                 AVG(p.description_ttr) AS mean_description_ttr,
                 AVG(p.body_ttr) AS mean_body_ttr,
                 COUNT(*) FILTER (WHERE p.description_status = 'ok')::BIGINT AS description_ok,
                 COUNT(*) FILTER (WHERE p.body_status = 'ok')::BIGINT AS body_ok
          FROM read_parquet('{j}') j JOIN read_parquet('{e4}') p USING (file_sha)
          WHERE j.cohort IS NOT NULL
          GROUP BY j.cohort, authorship_dimension, authorship_class
        """
        e4_rows.extend(dict(zip(["cohort", "authorship_dimension", "authorship_class", "n", "mean_description_tokens", "mean_body_tokens", "mean_description_ttr", "mean_body_ttr", "description_ok", "body_ok"], row)) for row in con.execute(query).fetchall())
    pq.write_table(pa.Table.from_pylist(e4_rows), e4_out / "phrasing_authorship_summary.parquet", compression="zstd")
    write_marker("E4-r02-e6-authorship", e4_out, len(e4_rows), ["phrasing_authorship_summary.parquet"])

    centers = np.load(Path("outputs/runs/E5-r01-primary/step5_clusters/primary_k64_seed17_centers.npz"))["centers"].astype(np.float32)
    e5 = str(Path("outputs/runs/E5-r01-primary/embeddings_body_prose.parquet")).replace("\\", "/")
    counts: dict[tuple[str, str, str, int], int] = defaultdict(int)
    denominators: dict[tuple[str, str, str], int] = defaultdict(int)
    reader = con.sql(f"""
      SELECT j.cohort, j.authorship_class_lower, j.creation_agent_explicit, j.maintenance_agent_explicit, j.authorship_unknown, e.embedding
      FROM read_parquet('{j}') j JOIN read_parquet('{e5}') e USING (file_sha)
      WHERE j.cohort IS NOT NULL AND e.embedding IS NOT NULL
    """).fetch_record_batch(rows_per_batch=args.batch_rows)
    for batch in reader:
        data = batch.to_pydict()
        vectors = np.asarray(data["embedding"], dtype=np.float32)
        labels = np.argmax(vectors @ centers.T, axis=1)
        for i, label in enumerate(labels.tolist()):
            base = {"combined_lower": data["authorship_class_lower"][i], "creation_evidence": "agent_evidence" if data["creation_agent_explicit"][i] else ("unknown_history" if data["authorship_unknown"][i] else "no_explicit_agent_evidence"), "maintenance_evidence": "agent_evidence" if data["maintenance_agent_explicit"][i] else ("unknown_history" if data["authorship_unknown"][i] else "no_explicit_agent_evidence")}
            for dimension, cls in base.items():
                cohort = data["cohort"][i]
                counts[(cohort, dimension, cls, int(label))] += 1
                denominators[(cohort, dimension, cls)] += 1
    concentration: list[dict[str, object]] = []
    for key, denominator in sorted(denominators.items()):
        cohort, dimension, cls = key
        values = np.asarray([counts.get((cohort, dimension, cls, cluster), 0) for cluster in range(64)], dtype=np.float64)
        shares = values[values > 0] / denominator
        entropy = float(-np.sum(shares * np.log(shares)))
        concentration.append({"cohort": cohort, "authorship_dimension": dimension, "authorship_class": cls, "n": denominator, "entropy": entropy, "normalized_entropy": entropy / math.log(64), "effective_cluster_count": math.exp(entropy), "clusters_for_80pct": int(np.searchsorted(np.cumsum(np.sort(shares)[::-1]), 0.8) + 1)})
    pq.write_table(pa.Table.from_pylist(concentration), e5_out / "semantic_authorship_summary.parquet", compression="zstd")
    write_marker("E5-r02-e6-authorship", e5_out, len(concentration), ["semantic_authorship_summary.parquet"])
    con.close()
    print(json.dumps({"status": "complete", "runs": ["E3-r02-e6-authorship", "E4-r02-e6-authorship", "E5-r02-e6-authorship"], "e3_rows": len(e3_rows), "e4_rows": len(e4_rows), "e5_rows": len(concentration)}, indent=2))


if __name__ == "__main__":
    main()
