#!/usr/bin/env python3
"""E5-r01 Step 3: Windows-safe external-worker embedding builder."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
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
    groups = [chunk_text(text) for text in texts]
    chunks = [chunk for group in groups for chunk in group]
    if not chunks:
        return [None] * len(texts)
    encoded = model.encode(chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    output: list[list[float] | None] = []
    offset = 0
    for group in groups:
        if not group:
            output.append(None)
            continue
        output.append(l2_normalize(np.asarray(encoded[offset : offset + len(group)], dtype=np.float32).mean(axis=0)).tolist())
        offset += len(group)
    return output


def worker(args: argparse.Namespace) -> None:
    import torch
    torch.set_num_threads(args.torch_threads)
    input_dir = Path(args.input_dir)
    result_dir = Path(args.result_dir)
    result_dir.mkdir(parents=True, exist_ok=True)
    status_path = result_dir / f"status-{args.shard:02d}.json"
    parts = result_dir / f"shard-{args.shard:02d}"
    parts.mkdir(parents=True, exist_ok=True)
    status_path.write_text(json.dumps({"shard": args.shard, "status": "starting", "rows_processed": 0, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    model = load_model(device=args.device)
    glob = str(input_dir / f"shard={args.shard}" / "*.parquet").replace("\\", "/")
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
            vectors = embed_batch(model, texts, args.model_batch_size)
            for record, vector in zip(records, vectors):
                record["embedding"] = vector
                embedded += vector is not None
            pq.write_table(pa.Table.from_pylist(records), parts / f"part-{part_number:06d}.parquet", compression="zstd")
            rows_done += len(rows); part_number += 1
            status_path.write_text(json.dumps({"shard": args.shard, "status": "running", "rows_processed": rows_done, "embedded_rows": embedded, "parts": part_number, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    finally:
        con.close()
    status_path.write_text(json.dumps({"shard": args.shard, "status": "complete", "rows_processed": rows_done, "embedded_rows": embedded, "parts": part_number, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")


def parent(args: argparse.Namespace) -> None:
    root = OUT_DIR / "runs" / args.run_id
    input_dir = Path(args.input_dir) if args.input_dir else OUT_DIR / "runs" / "E4-r01-primary" / "phrasing_input_shards"
    out = Path(args.out) if args.out else root / f"embeddings_{args.view}.parquet"
    result_dir = out.parent / f"{out.stem}.workers"
    progress = out.with_suffix(out.suffix + ".progress.json")
    complete = out.with_suffix(out.suffix + ".complete.json")
    if args.overwrite:
        for path in (out, progress, complete):
            if path.exists(): path.unlink()
        if result_dir.exists(): shutil.rmtree(result_dir)
    elif out.exists() or complete.exists() or result_dir.exists():
        raise SystemExit("output state exists; pass --overwrite to restart safely")
    result_dir.mkdir(parents=True, exist_ok=True)
    pending = list(range(args.shards)); active: dict[int, subprocess.Popen] = {}; started = time.time()
    script = str(Path(__file__).resolve())
    while pending or active:
        while pending and len(active) < args.workers:
            shard = pending.pop(0)
            command = [sys.executable, script, "--worker", "--shard", str(shard), "--view", args.view, "--device", args.device, "--input-dir", str(input_dir), "--result-dir", str(result_dir), "--batch-size", str(args.batch_size), "--model-batch-size", str(args.model_batch_size), "--torch-threads", str(args.torch_threads)]
            active[shard] = subprocess.Popen(command)
        done = []
        for shard, process in active.items():
            code = process.poll()
            if code is not None:
                if code != 0: raise SystemExit(f"embedding worker shard {shard} failed with exit code {code}")
                done.append(shard)
        for shard in done: del active[shard]
        statuses = []
        for shard in range(args.shards):
            path = result_dir / f"status-{shard:02d}.json"
            if path.exists(): statuses.append(json.loads(path.read_text(encoding="utf-8")))
        progress.write_text(json.dumps({"run_id": args.run_id, "view": args.view, "status": "running", "workers": args.workers, "statuses": statuses, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
        if active: time.sleep(5)
    parts_glob = str(result_dir / "shard-*" / "part-*.parquet").replace("\\", "/")
    temp = out.with_suffix(out.suffix + ".tmp")
    merge = duckdb.connect(); merge.execute("SET threads=1")
    merge.execute(f"COPY (SELECT * FROM read_parquet('{parts_glob}')) TO '{str(temp).replace(chr(92), '/')}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    count = merge.execute(f"SELECT COUNT(*)::BIGINT, COUNT(DISTINCT file_sha)::BIGINT, COUNT(*) FILTER (WHERE embedding IS NOT NULL)::BIGINT FROM read_parquet('{str(temp).replace(chr(92), '/')}')").fetchone(); merge.close()
    if count[0] != count[1]: raise SystemExit(f"duplicate embedding rows: {count}")
    temp.replace(out)
    summary = {"run_id": args.run_id, "view": args.view, "status": "complete", "embedding_version": EMBEDDING_VERSION, "embedding_dimension": EMBEDDING_DIMENSION, "device": args.device, "workers": args.workers, "torch_threads_per_worker": args.torch_threads, "rows_processed": int(count[0]), "rows_with_embeddings": int(count[2]), "elapsed_seconds": round(time.time() - started, 2)}
    progress.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8"); complete.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary"); ap.add_argument("--view", choices=["body_prose", "description", "combined"], default="body_prose"); ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu"); ap.add_argument("--input-dir", type=Path); ap.add_argument("--out", type=Path); ap.add_argument("--result-dir", type=Path); ap.add_argument("--shards", type=int, default=16); ap.add_argument("--workers", type=int, default=4); ap.add_argument("--batch-size", type=int, default=256); ap.add_argument("--model-batch-size", type=int, default=128); ap.add_argument("--torch-threads", type=int, default=2); ap.add_argument("--overwrite", action="store_true"); ap.add_argument("--worker", action="store_true"); ap.add_argument("--shard", type=int); args = ap.parse_args()
    if args.worker: worker(args)
    else: parent(args)


if __name__ == "__main__": main()
