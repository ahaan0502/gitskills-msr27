#!/usr/bin/env python3
"""E5 Step 3: one-model, restartable, bounded-batch embedding builder."""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gitskills.config import OUT_DIR
from gitskills.semantic import EMBEDDING_DIMENSION, EMBEDDING_VERSION, chunk_text, l2_normalize, load_model


def embed_batch(model, texts: list[object], batch_size: int) -> list[list[float] | None]:
    groups = [chunk_text(text) for text in texts]
    chunks = [chunk for group in groups for chunk in group]
    if not chunks:
        return [None] * len(texts)
    encoded = model.encode(chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    vectors: list[list[float] | None] = []
    offset = 0
    for group in groups:
        if not group:
            vectors.append(None)
            continue
        pooled = np.asarray(encoded[offset : offset + len(group)], dtype=np.float32).mean(axis=0)
        vectors.append(l2_normalize(pooled).tolist())
        offset += len(group)
    return vectors


def process_shard(model, shard: int, args: argparse.Namespace, shard_dir: Path) -> dict[str, int | str]:
    if shard_dir.exists():
        shutil.rmtree(shard_dir)
    shard_dir.mkdir(parents=True, exist_ok=True)
    glob = str(Path(args.input_dir) / f"shard={shard}" / "*.parquet").replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=1"); con.execute("SET preserve_insertion_order=false")
    con.execute(f"SELECT file_sha, fm_description, body_prose, cohort, location_class, catalog_flag, template_flag, bulk_repo_flag, repo_rank, description_language, body_language, description_status, body_status FROM read_parquet('{glob}') ORDER BY file_sha")
    rows_done = embedded = part_number = 0
    try:
        while True:
            rows = con.fetchmany(args.batch_size)
            if not rows:
                break
            texts: list[object] = []
            records: list[dict[str, object]] = []
            for row in rows:
                file_sha, description, body, cohort, location, catalog, template, bulk, repo_rank, desc_lang, body_lang, desc_status, body_status = row
                text_value = body if args.view == "body_prose" else description if args.view == "description" else (description or "") + "\n" + (body or "")
                texts.append(text_value)
                records.append({"file_sha": file_sha, "embedding_version": EMBEDDING_VERSION, "embedding_view": args.view, "cohort": cohort, "location_class": location, "catalog_flag": bool(catalog), "template_flag": bool(template), "bulk_repo_flag": bool(bulk), "repo_rank": repo_rank, "description_language": desc_lang, "body_language": body_lang, "description_status": desc_status, "body_status": body_status})
            for record, vector in zip(records, embed_batch(model, texts, args.model_batch_size)):
                record["embedding"] = vector
                embedded += vector is not None
            pq.write_table(pa.Table.from_pylist(records), shard_dir / f"part-{part_number:06d}.parquet", compression="zstd")
            rows_done += len(rows); part_number += 1
            (shard_dir.parent / f"status-{shard:02d}.json").write_text(json.dumps({"shard": shard, "status": "running", "rows_processed": rows_done, "embedded_rows": embedded, "parts": part_number, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    finally:
        con.close()
    status = {"shard": shard, "status": "complete", "rows_processed": rows_done, "embedded_rows": embedded, "parts": part_number, "updated_epoch": time.time()}
    (shard_dir.parent / f"status-{shard:02d}.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return status


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--view", choices=["body_prose", "description", "combined"], default="body_prose")
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    ap.add_argument("--input-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--shards", type=int, default=16)
    ap.add_argument("--batch-size", type=int, default=512)
    ap.add_argument("--model-batch-size", type=int, default=256)
    ap.add_argument("--torch-threads", type=int, default=4)
    ap.add_argument("--max-shards", type=int, default=16, help="Maximum number of not-yet-complete shards to process in this invocation.")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    import torch
    torch.set_num_threads(args.torch_threads)
    out = args.out
    workers_dir = out.parent / f"{out.stem}.workers"
    complete = out.with_suffix(out.suffix + ".complete.json")
    progress = out.with_suffix(out.suffix + ".progress.json")
    if args.overwrite:
        for path in (out, complete, progress):
            if path.exists(): path.unlink()
        if workers_dir.exists(): shutil.rmtree(workers_dir)
    workers_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    model = load_model(device=args.device)
    statuses: list[dict[str, object]] = []
    newly_processed = 0
    for shard in range(args.shards):
        status_path = workers_dir / f"status-{shard:02d}.json"
        shard_dir = workers_dir / f"shard-{shard:02d}"
        if status_path.exists() and json.loads(status_path.read_text(encoding="utf-8")).get("status") == "complete":
            statuses.append(json.loads(status_path.read_text(encoding="utf-8")))
            continue
        if newly_processed >= args.max_shards:
            break
        statuses.append(process_shard(model, shard, args, shard_dir))
        newly_processed += 1
        progress.write_text(json.dumps({"run_id": args.run_id, "status": "running", "device": args.device, "completed_shards": [s["shard"] for s in statuses if s.get("status") == "complete"], "newly_processed_shards": newly_processed, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    all_statuses = []
    for shard in range(args.shards):
        status_path = workers_dir / f"status-{shard:02d}.json"
        if status_path.exists():
            all_statuses.append(json.loads(status_path.read_text(encoding="utf-8")))
    if len(all_statuses) < args.shards or any(status.get("status") != "complete" for status in all_statuses):
        partial = {"run_id": args.run_id, "status": "partial", "device": args.device, "model_loaded_once": True, "completed_shards": sorted(int(status["shard"]) for status in all_statuses if status.get("status") == "complete"), "newly_processed_shards": newly_processed, "updated_epoch": time.time()}
        progress.write_text(json.dumps(partial, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(partial, indent=2))
        return
    parts_glob = str(workers_dir / "shard-*" / "part-*.parquet").replace("\\", "/")
    temp = out.with_suffix(out.suffix + ".tmp")
    merge = duckdb.connect(); merge.execute("SET threads=1")
    merge.execute(f"COPY (SELECT * FROM read_parquet('{parts_glob}')) TO '{str(temp).replace(chr(92), '/')}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    count = merge.execute(f"SELECT COUNT(*)::BIGINT, COUNT(DISTINCT file_sha)::BIGINT, COUNT(*) FILTER (WHERE embedding IS NOT NULL)::BIGINT FROM read_parquet('{str(temp).replace(chr(92), '/')}')").fetchone(); merge.close()
    if count[0] != count[1]: raise SystemExit(f"duplicate embedding rows: {count}")
    temp.replace(out)
    summary = {"run_id": args.run_id, "view": args.view, "status": "complete", "embedding_version": EMBEDDING_VERSION, "embedding_dimension": EMBEDDING_DIMENSION, "device": args.device, "model_loaded_once": True, "rows_processed": int(count[0]), "rows_with_embeddings": int(count[2]), "elapsed_seconds": round(time.time() - started, 2)}
    progress.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8"); complete.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
