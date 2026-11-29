#!/usr/bin/env python3
"""Benchmark bounded head/tail v1 embeddings against the full-window v1 method."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import numpy as np
from sentence_transformers import SentenceTransformer

from gitskills.semantic import bounded_head_tail, chunk_text, l2_normalize


MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"


def embed(model, texts: list[str], bounded: bool, batch_size: int) -> tuple[np.ndarray, float, int]:
    started = time.time()
    groups = [bounded_head_tail(text) if bounded else chunk_text(text) for text in texts]
    chunks = [chunk for group in groups for chunk in group]
    encoded = model.encode(chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    vectors = []
    offset = 0
    for group in groups:
        pooled = np.asarray(encoded[offset : offset + len(group)], dtype=np.float32).mean(axis=0)
        offset += len(group)
        vectors.append(l2_normalize(pooled))
    return np.vstack(vectors), time.time() - started, len(chunks)


def overlap(left: np.ndarray, right: np.ndarray) -> float:
    left_sim = left @ left.T; right_sim = right @ right.T
    np.fill_diagonal(left_sim, -np.inf); np.fill_diagonal(right_sim, -np.inf)
    return float(np.mean(np.argmax(left_sim, axis=1) == np.argmax(right_sim, axis=1)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--sample-size", type=int, default=5000)
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step3_bounded_benchmark"
    out.mkdir(parents=True, exist_ok=True)
    input_dir = args.input_dir or Path("outputs") / "runs" / "E4-r01-primary" / "phrasing_input_shards"
    glob = str(input_dir / "shard=*" / "*.parquet").replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=1")
    sample = con.execute(f"SELECT file_sha, body_prose FROM read_parquet('{glob}') WHERE body_prose IS NOT NULL AND TRIM(body_prose) <> '' ORDER BY hash(file_sha) LIMIT {args.sample_size}").fetchall(); con.close()
    texts = [row[1] for row in sample]
    model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device=args.device, local_files_only=False)
    full, full_seconds, full_chunks = embed(model, texts, False, args.batch_size)
    bounded, bounded_seconds, bounded_chunks = embed(model, texts, True, args.batch_size)
    repeat, _, _ = embed(model, texts, True, args.batch_size)
    result = {"run_id": args.run_id, "status": "complete", "sample_size": len(texts), "device": args.device, "model_id": MODEL_ID, "model_revision": MODEL_REVISION, "full_window_seconds": round(full_seconds, 3), "full_rows_per_second": round(len(texts) / full_seconds, 3), "full_chunk_count": full_chunks, "bounded_seconds": round(bounded_seconds, 3), "bounded_rows_per_second": round(len(texts) / bounded_seconds, 3), "bounded_chunk_count": bounded_chunks, "speedup": round(full_seconds / bounded_seconds, 3), "bounded_repeat_max_abs_difference": float(np.max(np.abs(bounded - repeat))), "full_bounded_nearest_neighbor_overlap": overlap(full, bounded), "bounded_window_words": 128, "full_population_processing_started": False}
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__": main()
