#!/usr/bin/env python3
"""E5-r01 Step 3: build durable representative embeddings for one text view."""
from __future__ import annotations

import argparse
import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gitskills.config import OUT_DIR
from gitskills.semantic import EMBEDDING_DIMENSION, EMBEDDING_VERSION, chunk_text, l2_normalize, load_model


def embed_batch(model: Any, texts: list[object], batch_size: int) -> list[list[float] | None]:
    chunk_groups: list[list[str]] = [chunk_text(text) for text in texts]
    all_chunks = [chunk for group in chunk_groups for chunk in group]
    if not all_chunks:
        return [None for _ in texts]
    encoded = model.encode(all_chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    vectors: list[list[float] | None] = []
    offset = 0
    for group in chunk_groups:
        if not group:
            vectors.append(None)
            continue
        pooled = np.asarray(encoded[offset : offset + len(group)], dtype=np.float32).mean(axis=0)
        offset += len(group)
        vectors.append(l2_normalize(pooled).astype(np.float32).tolist())
    return vectors


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--view", choices=["body_prose", "description", "combined"], default="body_prose")
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--shards", type=int, default=16)
    ap.add_argument("--batch-size", type=int, default=256)
    ap.add_argument("--model-batch-size", type=int, default=128)
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    if args.shards < 1 or args.batch_size < 1 or args.model_batch_size < 1:
        raise SystemExit("shards and batch sizes must be positive")
    root = OUT_DIR / "runs" / args.run_id
    input_dir = args.input_dir or OUT_DIR / "runs" / "E4-r01-primary" / "phrasing_input_shards"
    out = args.out or root / f"embeddings_{args.view}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = out.parent / f"{out.stem}.parts"
    progress_path = out.with_suffix(out.suffix + ".progress.json")
    complete_path = out.with_suffix(out.suffix + ".complete.json")
    heartbeat_path = out.with_suffix(out.suffix + ".heartbeat.json")
    log_path = out.with_suffix(out.suffix + ".run.log")
    if args.overwrite:
        for path in (out, progress_path, complete_path, heartbeat_path, log_path):
            if path.exists():
                path.unlink()
        if parts.exists():
            shutil.rmtree(parts)
    elif out.exists() or complete_path.exists() or parts.exists():
        raise SystemExit("output state exists; pass --overwrite to restart safely")
    parts.mkdir(parents=True, exist_ok=True)

    def log(message: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    heartbeat: dict[str, object] = {"run_id": args.run_id, "view": args.view, "status": "starting", "updated_epoch": time.time()}
    heartbeat_lock = threading.Lock()
    stop_heartbeat = threading.Event()

    def write_heartbeat() -> None:
        while not stop_heartbeat.wait(5):
            with heartbeat_lock:
                heartbeat["updated_epoch"] = time.time()
                heartbeat_path.write_text(json.dumps(heartbeat, indent=2) + "\n", encoding="utf-8")

    thread = threading.Thread(target=write_heartbeat, name="e5-embedding-heartbeat", daemon=True)
    thread.start()
    model = load_model(device="cpu")
    total = 0
    embedded = 0
    completed_shards: list[int] = []
    started = time.time()
    try:
        for shard in range(args.shards):
            shard_glob = str(input_dir / f"shard={shard}" / "*.parquet").replace("\\", "/")
            con = duckdb.connect()
            con.execute("SET threads=1")
            con.execute("SET preserve_insertion_order=false")
            con.execute(f"SELECT file_sha, fm_description, body_prose, cohort, location_class, catalog_flag, template_flag, bulk_repo_flag, repo_rank, description_language, body_language, description_status, body_status FROM read_parquet('{shard_glob}') ORDER BY file_sha")
            shard_rows = 0
            shard_embedded = 0
            batch_number = 0
            try:
                while True:
                    rows = con.fetchmany(args.batch_size)
                    if not rows:
                        break
                    texts: list[object] = []
                    records: list[dict[str, object]] = []
                    for row in rows:
                        file_sha, description, body, cohort, location, catalog, template, bulk, repo_rank, desc_lang, body_lang, desc_status, body_status = row
                        if args.view == "body_prose":
                            text_value = body
                            status = body_status
                        elif args.view == "description":
                            text_value = description
                            status = desc_status
                        else:
                            text_value = (description or "") + "\n" + (body or "")
                            status = "combined"
                        texts.append(text_value)
                        records.append({
                            "file_sha": file_sha, "embedding_version": EMBEDDING_VERSION, "embedding_view": args.view,
                            "cohort": cohort, "location_class": location, "catalog_flag": bool(catalog),
                            "template_flag": bool(template), "bulk_repo_flag": bool(bulk), "repo_rank": repo_rank,
                            "description_language": desc_lang, "body_language": body_lang,
                            "description_status": desc_status, "body_status": body_status,
                            "source_view_status": status,
                        })
                    record_started = time.monotonic()
                    vectors = embed_batch(model, texts, args.model_batch_size)
                    for record, vector in zip(records, vectors):
                        record["embedding"] = vector
                        if vector is not None:
                            embedded += 1
                            shard_embedded += 1
                    elapsed = time.monotonic() - record_started
                    if elapsed >= 30:
                        log(f"slow_batch shard={shard} batch={batch_number} elapsed_seconds={elapsed:.1f} rows={len(rows)}")
                    part = parts / f"shard-{shard:02d}-part-{batch_number:06d}.parquet"
                    pq.write_table(pa.Table.from_pylist(records), part, compression="zstd")
                    total += len(rows)
                    shard_rows += len(rows)
                    batch_number += 1
                    with heartbeat_lock:
                        heartbeat.update({"status": "embedding", "shard": shard, "rows_completed": total, "embedded_rows": embedded, "shard_rows_completed": shard_rows, "updated_epoch": time.time()})
                    progress_path.write_text(json.dumps({"run_id": args.run_id, "view": args.view, "status": "running", "shards": args.shards, "completed_shards": completed_shards, "active_shard": shard, "rows_completed": total, "embedded_rows": embedded, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
            finally:
                con.close()
            completed_shards.append(shard)
            log(f"completed shard={shard + 1}/{args.shards} rows={shard_rows:,} embedded={shard_embedded:,} total={total:,}")
    finally:
        stop_heartbeat.set()
        thread.join(timeout=2)

    temp = out.with_suffix(out.suffix + ".tmp")
    if temp.exists():
        temp.unlink()
    merge = duckdb.connect()
    merge.execute("SET threads=1")
    parts_glob = str(parts / "shard-*-part-*.parquet").replace("\\", "/")
    merge.execute(f"COPY (SELECT * FROM read_parquet('{parts_glob}')) TO '{str(temp).replace(chr(92), '/')}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    check = merge.execute(f"SELECT COUNT(*)::BIGINT, COUNT(DISTINCT file_sha)::BIGINT, COUNT(*) FILTER (WHERE embedding IS NOT NULL)::BIGINT FROM read_parquet('{str(temp).replace(chr(92), '/')}')").fetchone()
    merge.close()
    if check[0] != total or check[1] != total or check[2] != embedded:
        raise SystemExit(f"final count check failed: rows={check[0]} distinct={check[1]} embedded={check[2]} expected={total}/{embedded}")
    temp.replace(out)
    summary = {"run_id": args.run_id, "view": args.view, "status": "complete", "embedding_version": EMBEDDING_VERSION, "embedding_dimension": EMBEDDING_DIMENSION, "shards": args.shards, "rows_processed": total, "rows_with_embeddings": embedded, "elapsed_seconds": round(time.time() - started, 2), "model_device": "cpu"}
    progress_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    complete_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
