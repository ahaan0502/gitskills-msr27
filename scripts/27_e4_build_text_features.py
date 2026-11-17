#!/usr/bin/env python3
"""E4-r01 Step 2: build sharded, durable normalized text features."""
from __future__ import annotations

import argparse
import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from gitskills.config import OUT_DIR, RAW_DIR
from gitskills.phrasing import PHRASING_VERSION, text_stats, tokenize


def _one(item: tuple[Any, ...]) -> dict[str, Any]:
    (
        file_sha, description, body, desc_lang, body_lang, desc_status, body_status,
        cohort, location, catalog, template, bulk, repo_rank, parse_error,
    ) = item
    desc_tokens = tokenize(description) if desc_status not in {"excluded_parse_error", "excluded_structural"} else []
    body_tokens = tokenize(body) if body_status not in {"excluded_parse_error", "excluded_structural"} else []
    desc_count, desc_types, desc_ttr = text_stats(desc_tokens)
    body_count, body_types, body_ttr = text_stats(body_tokens)
    return {
        "file_sha": file_sha, "phrasing_version": PHRASING_VERSION,
        "cohort": cohort, "location_class": location,
        "catalog_flag": bool(catalog), "template_flag": bool(template),
        "bulk_repo_flag": bool(bulk), "repo_rank": repo_rank,
        "parse_error_present": bool(parse_error),
        "description_language": desc_lang, "body_language": body_lang,
        "description_status": desc_status, "body_status": body_status,
        "description_token_count": desc_count, "description_type_count": desc_types,
        "description_ttr": desc_ttr, "body_token_count": body_count,
        "body_type_count": body_types, "body_ttr": body_ttr,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--raw", type=Path, default=RAW_DIR)
    ap.add_argument("--skills", type=Path, default=OUT_DIR / "skills.parquet")
    ap.add_argument("--flags", type=Path, default=OUT_DIR / "skills_flags.parquet")
    ap.add_argument("--language", type=Path, default=OUT_DIR / "e1_language.parquet")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--batch-size", type=int, default=250)
    ap.add_argument("--shards", type=int, default=16)
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    if args.batch_size < 1 or args.shards < 1:
        raise SystemExit("--batch-size and --shards must be positive")
    out = args.out or OUT_DIR / "runs" / args.run_id / "phrasing_features.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    input_dir = out.parent / "phrasing_input_shards"
    parts = out.parent / f"{out.stem}.parts"
    progress = out.parent / f"{out.stem}.progress.json"
    complete = out.parent / f"{out.stem}.complete.json"
    log_path = out.parent / f"{out.stem}.run.log"
    heartbeat_path = out.parent / f"{out.stem}.heartbeat.json"
    if args.overwrite:
        for path in (out, progress, complete, log_path, heartbeat_path):
            if path.exists(): path.unlink()
        for directory in (parts, input_dir):
            if directory.exists(): shutil.rmtree(directory)
    elif out.exists() or complete.exists() or parts.exists() or input_dir.exists():
        raise SystemExit("Output state exists; pass --overwrite to restart safely")
    parts.mkdir(parents=True, exist_ok=True)

    def log(message: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as handle: handle.write(line + "\n")

    heartbeat = {"run_id": args.run_id, "status": "starting", "updated_epoch": time.time()}
    heartbeat_lock = threading.Lock()
    stop_heartbeat = threading.Event()

    def write_heartbeat() -> None:
        while not stop_heartbeat.wait(5):
            with heartbeat_lock:
                heartbeat["updated_epoch"] = time.time()
                heartbeat_path.write_text(json.dumps(heartbeat, indent=2) + "\n", encoding="utf-8")

    heartbeat_thread = threading.Thread(target=write_heartbeat, name="e4-heartbeat", daemon=True)
    heartbeat_thread.start()

    raw = str(args.raw / "artifacts" / "*.parquet").replace("\\", "/")
    skills = str(args.skills).replace("\\", "/")
    flags = str(args.flags).replace("\\", "/")
    language = str(args.language).replace("\\", "/")
    joined = f"""
      SELECT s.file_sha, s.fm_description, s.body_prose,
             l.description_language, l.body_language, l.description_status, l.body_status,
             CASE WHEN TRY_CAST(a.first_commit_at AS TIMESTAMP)
                        BETWEEN TIMESTAMP '2025-10-01' AND TIMESTAMP '2026-07-31 23:59:59'
                  THEN strftime(TRY_CAST(a.first_commit_at AS TIMESTAMP), '%Y-%m')
                  ELSE 'other_or_undated' END AS cohort,
             COALESCE(a.location_class, 'unknown') AS location_class,
             f.catalog_flag, f.template_flag, f.bulk_repo_flag, f.repo_rank, s.parse_error
      FROM read_parquet('{skills}') s
      JOIN read_parquet('{language}') l USING (file_sha)
      JOIN read_parquet('{raw}') a USING (file_sha)
      JOIN read_parquet('{flags}') f USING (file_sha)
      WHERE a.dedup_primary = 1
    """
    con = duckdb.connect()
    con.execute("SET threads=1")
    con.execute("SET preserve_insertion_order=false")
    input_dir.mkdir(parents=True, exist_ok=True)
    shard_expr = f"(((hash(file_sha) % {args.shards}) + {args.shards}) % {args.shards})::INTEGER AS shard"
    log(f"materializing {args.shards} deterministic input shards")
    con.execute(f"COPY (SELECT *, {shard_expr} FROM ({joined})) TO '{str(input_dir).replace(chr(92), '/')}' (FORMAT PARQUET, PARTITION_BY (shard), OVERWRITE_OR_IGNORE)")
    con.close()
    log("input shard materialization complete")

    total = 0
    completed_shards: list[int] = []
    started = time.time()
    try:
      for shard in range(args.shards):
        shard_glob = str(input_dir / f"shard={shard}" / "*.parquet").replace("\\", "/")
        shard_con = duckdb.connect()
        shard_con.execute("SET threads=1")
        shard_con.execute("SET preserve_insertion_order=false")
        shard_con.execute(f"SELECT * EXCLUDE (shard) FROM read_parquet('{shard_glob}') ORDER BY file_sha")
        shard_rows = 0
        batch_number = 0
        try:
            while True:
                batch = shard_con.fetchmany(args.batch_size)
                if not batch: break
                records = []
                for record_index, row in enumerate(batch):
                    record_started = time.monotonic()
                    with heartbeat_lock:
                        heartbeat.update({
                            "status": "normalizing", "shard": shard,
                            "shard_rows_completed": shard_rows + record_index,
                            "rows_completed": total + record_index,
                            "batch_size": len(batch), "batch_record_index": record_index,
                            "description_chars": len(row[1] or ""), "body_chars": len(row[2] or ""),
                            "record_started_epoch": time.time(),
                        })
                    records.append(_one(tuple(row)))
                    elapsed = time.monotonic() - record_started
                    if elapsed >= 5:
                        log(f"slow_record shard={shard} batch={batch_number} index={record_index} elapsed_seconds={elapsed:.1f} description_chars={len(row[1] or '')} body_chars={len(row[2] or '')}")
                part_path = parts / f"shard-{shard:02d}-part-{batch_number:06d}.parquet"
                pq.write_table(pa.Table.from_pylist(records), part_path, compression="zstd")
                shard_rows += len(records); total += len(records); batch_number += 1
                progress.write_text(json.dumps({
                    "run_id": args.run_id, "phrasing_version": PHRASING_VERSION,
                    "status": "running", "shards": args.shards,
                    "completed_shards": completed_shards, "active_shard": shard,
                    "active_shard_rows": shard_rows, "rows_completed": total,
                    "updated_epoch": time.time(),
                }, indent=2) + "\n", encoding="utf-8")
        finally:
            shard_con.close()
        completed_shards.append(shard)
        log(f"completed shard={shard + 1}/{args.shards} rows={shard_rows:,} total={total:,}")
    finally:
        stop_heartbeat.set()
        heartbeat_thread.join(timeout=2)

    temp = out.with_suffix(out.suffix + ".tmp")
    if temp.exists(): temp.unlink()
    merge = duckdb.connect(); merge.execute("SET threads=1")
    parts_glob = str(parts / "shard-*-part-*.parquet").replace("\\", "/")
    temp_path = str(temp).replace("\\", "/")
    merge.execute(f"COPY (SELECT * FROM read_parquet('{parts_glob}')) TO '{temp_path}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    check = merge.execute(f"SELECT COUNT(*)::BIGINT, COUNT(DISTINCT file_sha)::BIGINT FROM read_parquet('{temp_path}')").fetchone()
    merge.close()
    if check != (total, total): raise SystemExit(f"final count check failed: rows={check[0]} distinct_file_sha={check[1]} expected={total}")
    temp.replace(out)
    state = {
        "run_id": args.run_id, "phrasing_version": PHRASING_VERSION, "status": "complete",
        "rows": total, "distinct_file_sha": total, "shards": args.shards,
        "batches": sum(1 for _ in parts.glob("*.parquet")),
        "elapsed_seconds": round(time.time() - started, 2), "completed_epoch": time.time(),
    }
    complete.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    progress.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    heartbeat_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    log(f"complete rows={total:,} output={out}")


if __name__ == "__main__": main()
