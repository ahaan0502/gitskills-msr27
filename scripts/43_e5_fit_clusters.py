#!/usr/bin/env python3
"""E5 Step 5: fit deterministic cluster models on the equal-sized training sample."""
from __future__ import annotations

import argparse
import json
from itertools import combinations
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import adjusted_rand_score

from gitskills.semantic import EMBEDDING_DIMENSION, EMBEDDING_VERSION


def remap_labels(model: MiniBatchKMeans, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    centers = np.asarray(model.cluster_centers_, dtype=np.float32)
    order = sorted(range(len(centers)), key=lambda index: tuple(np.round(centers[index], 8)))
    mapping = np.empty(len(order), dtype=np.int32)
    for new_id, old_id in enumerate(order):
        mapping[old_id] = new_id
    return mapping[labels], centers[order]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--embedding", type=Path, default=None)
    ap.add_argument("--sample-size", type=int, default=1263)
    ap.add_argument("--ks", default="16,32,64,128")
    ap.add_argument("--seeds", default="17,29,41")
    ap.add_argument("--batch-size", type=int, default=1024)
    ap.add_argument("--max-iter", type=int, default=200)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    embedding = args.embedding or Path("outputs") / "runs" / args.run_id / "embeddings_body_prose.parquet"
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step5_clusters"
    out.mkdir(parents=True, exist_ok=True)
    ks = [int(value) for value in args.ks.split(",")]
    seeds = [int(value) for value in args.seeds.split(",")]
    emb = str(embedding).replace("\\", "/")
    con = duckdb.connect()
    con.execute("SET threads=4")
    rows = con.execute(f"""
        WITH ranked AS (
          SELECT file_sha, cohort, embedding,
                 ROW_NUMBER() OVER (PARTITION BY cohort ORDER BY hash(file_sha), file_sha) AS cohort_rank
          FROM read_parquet('{emb}')
          WHERE embedding IS NOT NULL AND cohort IS NOT NULL AND cohort <> 'other_or_undated'
        )
        SELECT file_sha, cohort, embedding
        FROM ranked
        WHERE cohort_rank <= {args.sample_size}
        ORDER BY cohort, cohort_rank
    """).fetchall()
    con.close()
    if not rows:
        raise SystemExit("No usable cohort embeddings were found")
    cohorts = [row[1] for row in rows]
    cohort_counts = {cohort: cohorts.count(cohort) for cohort in sorted(set(cohorts))}
    if len(cohort_counts) != 10 or any(count != args.sample_size for count in cohort_counts.values()):
        raise SystemExit(f"Expected ten equal cohorts of {args.sample_size}: {cohort_counts}")
    file_shas = [row[0] for row in rows]
    X = np.asarray([row[2] for row in rows], dtype=np.float32)
    if X.ndim != 2 or X.shape[1] != EMBEDDING_DIMENSION:
        raise SystemExit(f"Unexpected embedding matrix shape: {X.shape}")
    assignments: list[dict[str, object]] = []
    summaries: list[dict[str, object]] = []
    all_labels: dict[tuple[int, int], np.ndarray] = {}
    for k in ks:
        for seed in seeds:
            model = MiniBatchKMeans(n_clusters=k, random_state=seed, batch_size=args.batch_size, max_iter=args.max_iter, n_init=1, reassignment_ratio=0.01)
            raw_labels = model.fit_predict(X)
            labels, centers = remap_labels(model, raw_labels)
            all_labels[(k, seed)] = labels
            counts = np.bincount(labels, minlength=k)
            summaries.append({"run_id": args.run_id, "embedding_version": EMBEDDING_VERSION, "k": k, "seed": seed, "sample_rows": int(X.shape[0]), "inertia": float(model.inertia_), "min_cluster_size": int(counts.min()), "max_cluster_size": int(counts.max()), "empty_clusters": int(np.count_nonzero(counts == 0))})
            if k == 64 and seed == 17:
                np.savez_compressed(out / "primary_k64_seed17_centers.npz", centers=centers)
            for file_sha, cohort, label in zip(file_shas, cohorts, labels.tolist()):
                assignments.append({"file_sha": file_sha, "cohort": cohort, "k": k, "seed": seed, "cluster_id": int(label)})
    stability: list[dict[str, object]] = []
    for k in ks:
        for left, right in combinations(seeds, 2):
            stability.append({"run_id": args.run_id, "k": k, "seed_left": left, "seed_right": right, "adjusted_rand_index": float(adjusted_rand_score(all_labels[(k, left)], all_labels[(k, right)]))})
    pq.write_table(pa.Table.from_pylist(assignments), out / "training_assignments.parquet", compression="zstd")
    pq.write_table(pa.Table.from_pylist(summaries), out / "cluster_model_summary.parquet", compression="zstd")
    pq.write_table(pa.Table.from_pylist(stability), out / "cluster_stability.parquet", compression="zstd")
    result = {"run_id": args.run_id, "status": "complete", "embedding_version": EMBEDDING_VERSION, "embedding_dimension": EMBEDDING_DIMENSION, "sample_size_per_cohort": args.sample_size, "cohort_counts": cohort_counts, "training_rows": int(X.shape[0]), "ks": ks, "seeds": seeds, "batch_size": args.batch_size, "max_iter": args.max_iter, "primary_k": 64, "primary_seed": 17, "assignment_rows": len(assignments), "outputs": ["training_assignments.parquet", "cluster_model_summary.parquet", "cluster_stability.parquet", "primary_k64_seed17_centers.npz"]}
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
