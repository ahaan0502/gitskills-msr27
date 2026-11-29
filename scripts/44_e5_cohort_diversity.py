#!/usr/bin/env python3
"""E5 Step 6: cohort distance and cluster-concentration summaries."""
from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


def quantiles(values: np.ndarray) -> dict[str, float]:
    q = np.quantile(values, [0.10, 0.25, 0.50, 0.75, 0.90])
    return {"mean": float(np.mean(values)), "q10": float(q[0]), "q25": float(q[1]), "median": float(q[2]), "q75": float(q[3]), "q90": float(q[4])}


def concentration(labels: np.ndarray, k: int) -> tuple[float, float, float, int]:
    counts = np.bincount(labels, minlength=k).astype(np.float64)
    shares = counts[counts > 0] / len(labels)
    entropy = float(-np.sum(shares * np.log(shares)))
    normalized = float(entropy / np.log(k))
    effective = float(np.exp(entropy))
    coverage = int(np.searchsorted(np.cumsum(np.sort(shares)[::-1]), 0.8) + 1)
    return entropy, normalized, effective, coverage


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--embedding", type=Path, default=None)
    ap.add_argument("--cluster-dir", type=Path, default=None)
    ap.add_argument("--sample-size", type=int, default=1263)
    ap.add_argument("--between-pair-budget", type=int, default=100000)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    embedding = args.embedding or Path("outputs") / "runs" / args.run_id / "embeddings_body_prose.parquet"
    cluster_dir = args.cluster_dir or Path("outputs") / "runs" / args.run_id / "step5_clusters"
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step6_cohort_diversity"
    out.mkdir(parents=True, exist_ok=True)
    emb = str(embedding).replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=4")
    rows = con.execute(f"""
        WITH ranked AS (
          SELECT file_sha, cohort, embedding,
                 ROW_NUMBER() OVER (PARTITION BY cohort ORDER BY hash(file_sha), file_sha) AS cohort_rank
          FROM read_parquet('{emb}')
          WHERE embedding IS NOT NULL AND cohort IS NOT NULL AND cohort <> 'other_or_undated'
        )
        SELECT file_sha, cohort, embedding FROM ranked
        WHERE cohort_rank <= {args.sample_size} ORDER BY cohort, cohort_rank
    """).fetchall()
    con.close()
    if len(rows) != args.sample_size * 10:
        raise SystemExit(f"Expected {args.sample_size * 10} sample rows, found {len(rows)}")
    file_shas = [row[0] for row in rows]
    cohorts = [row[1] for row in rows]
    X = np.asarray([row[2] for row in rows], dtype=np.float32)
    cohort_names = sorted(set(cohorts))
    cohort_index = {cohort: np.flatnonzero(np.asarray(cohorts) == cohort) for cohort in cohort_names}
    distance_rows: list[dict[str, object]] = []
    within_values: list[np.ndarray] = []
    for cohort in cohort_names:
        matrix = X[cohort_index[cohort]]
        similarities = matrix @ matrix.T
        upper = similarities[np.triu_indices(len(matrix), k=1)]
        distances = 1.0 - upper
        within_values.append(distances)
        distance_rows.append({"run_id": args.run_id, "relation": "within_cohort", "cohort_a": cohort, "cohort_b": cohort, "pair_budget": int(len(distances)), "exact_pairs": True, **quantiles(distances)})
    all_within = np.concatenate(within_values)
    distance_rows.append({"run_id": args.run_id, "relation": "within_all_cohorts", "cohort_a": "all", "cohort_b": "all", "pair_budget": int(len(all_within)), "exact_pairs": True, **quantiles(all_within)})
    for left, right in combinations(cohort_names, 2):
        left_matrix = X[cohort_index[left]]
        right_matrix = X[cohort_index[right]]
        similarities = (left_matrix @ right_matrix.T).reshape(-1)
        count = min(args.between_pair_budget, len(similarities))
        distances = 1.0 - similarities[:count]
        distance_rows.append({"run_id": args.run_id, "relation": "between_cohort", "cohort_a": left, "cohort_b": right, "pair_budget": int(count), "exact_pairs": count == len(similarities), **quantiles(distances)})
    pq.write_table(pa.Table.from_pylist(distance_rows), out / "pairwise_distance_summary.parquet", compression="zstd")

    assignment_path = str((cluster_dir / "training_assignments.parquet")).replace("\\", "/")
    assignment_rows = duckdb.connect().execute(f"SELECT file_sha, k, seed, cluster_id FROM read_parquet('{assignment_path}')").fetchall()
    assignment_map = {(row[0], int(row[1]), int(row[2])): int(row[3]) for row in assignment_rows}
    concentration_rows: list[dict[str, object]] = []
    for k in (16, 32, 64, 128):
        for seed in (17, 29, 41):
            for cohort in cohort_names:
                labels = np.asarray([assignment_map[(file_shas[index], k, seed)] for index in cohort_index[cohort]], dtype=np.int32)
                entropy, normalized, effective, coverage = concentration(labels, k)
                concentration_rows.append({"run_id": args.run_id, "k": k, "seed": seed, "cohort": cohort, "sample_rows": int(len(labels)), "entropy": entropy, "normalized_entropy": normalized, "effective_cluster_count": effective, "clusters_for_80pct": coverage})
    pq.write_table(pa.Table.from_pylist(concentration_rows), out / "cohort_cluster_concentration.parquet", compression="zstd")
    result = {"run_id": args.run_id, "status": "complete", "sample_size_per_cohort": args.sample_size, "cohorts": cohort_names, "training_rows": len(rows), "within_pairs_exact": int(len(all_within)), "between_pair_budget_per_cohort_pair": args.between_pair_budget, "between_cohort_pairs": len(list(combinations(cohort_names, 2))), "outputs": ["pairwise_distance_summary.parquet", "cohort_cluster_concentration.parquet"]}
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
