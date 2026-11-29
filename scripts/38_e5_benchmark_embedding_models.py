#!/usr/bin/env python3
"""Benchmark the v1 and candidate v2 multilingual embedding models on a fixed sample."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import numpy as np
from sentence_transformers import SentenceTransformer

from gitskills.semantic import chunk_text, l2_normalize


V1_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
V1_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
V2_ID = "intfloat/multilingual-e5-small"
V2_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def embed(model: SentenceTransformer, texts: list[str], batch_size: int, prefix: str = "") -> tuple[np.ndarray, float]:
    started = time.time()
    groups = [chunk_text(prefix + text) for text in texts]
    chunks = [chunk for group in groups for chunk in group]
    encoded = model.encode(chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    vectors = []
    offset = 0
    for group in groups:
        pooled = np.asarray(encoded[offset : offset + len(group)], dtype=np.float32).mean(axis=0)
        offset += len(group)
        vectors.append(l2_normalize(pooled))
    return np.vstack(vectors), time.time() - started


def neighbor_overlap(left: np.ndarray, right: np.ndarray) -> float:
    left_sim = left @ left.T
    right_sim = right @ right.T
    np.fill_diagonal(left_sim, -np.inf); np.fill_diagonal(right_sim, -np.inf)
    return float(np.mean(np.argmax(left_sim, axis=1) == np.argmax(right_sim, axis=1)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--sample-size", type=int, default=5000)
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step3_embedding_benchmark"
    out.mkdir(parents=True, exist_ok=True)
    input_glob = str(Path("outputs") / "runs" / "E4-r01-primary" / "phrasing_input_shards" / "shard=*" / "*.parquet").replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=1")
    sample = con.execute(f"SELECT file_sha, body_prose FROM read_parquet('{input_glob}') WHERE body_prose IS NOT NULL AND TRIM(body_prose) <> '' ORDER BY hash(file_sha) LIMIT {args.sample_size}").fetchall(); con.close()
    ids = [row[0] for row in sample]; texts = [row[1] for row in sample]
    if len(texts) != args.sample_size: raise SystemExit(f"sample shortfall: {len(texts)}")

    results = []
    v1 = SentenceTransformer(V1_ID, revision=V1_REVISION, device="cpu", local_files_only=True)
    v1_vectors, v1_seconds = embed(v1, texts, args.batch_size)
    results.append({"model": V1_ID, "revision": V1_REVISION, "dimension": int(v1_vectors.shape[1]), "seconds": round(v1_seconds, 3), "rows_per_second": round(len(texts) / v1_seconds, 3), "mean_norm": float(np.linalg.norm(v1_vectors, axis=1).mean())})
    del v1
    v2 = SentenceTransformer(V2_ID, revision=V2_REVISION, device="cpu", local_files_only=True)
    v2_vectors, v2_seconds = embed(v2, texts, args.batch_size, prefix="passage: ")
    results.append({"model": V2_ID, "revision": V2_REVISION, "dimension": int(v2_vectors.shape[1]), "seconds": round(v2_seconds, 3), "rows_per_second": round(len(texts) / v2_seconds, 3), "mean_norm": float(np.linalg.norm(v2_vectors, axis=1).mean())})
    repeat, _ = embed(v2, texts, args.batch_size, prefix="passage: ")
    metadata = {"run_id": args.run_id, "status": "complete", "sample_size": len(texts), "sample_selection": "hash(file_sha) ascending among nonempty body prose", "models": results, "v2_repeat_max_abs_difference": float(np.max(np.abs(v2_vectors - repeat))), "v1_v2_nearest_neighbor_overlap": neighbor_overlap(v1_vectors, v2_vectors), "v2_prefix": "passage: ", "full_population_processing_started": False}
    (out / "summary.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__": main()
