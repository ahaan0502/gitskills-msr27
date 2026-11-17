#!/usr/bin/env python3
"""E4-r01 Step 4: compute overall lexical diversity and vocabulary concentration."""
from __future__ import annotations

import argparse
import json
import math
import shutil
import time
from collections import Counter
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from gitskills.config import OUT_DIR
from gitskills.phrasing import PHRASING_VERSION, text_stats, tokenize


VIEWS = ("description", "body_prose", "combined")


def bucket(count: int) -> str:
    if count == 0:
        return "0"
    if count <= 10:
        return "1-10"
    if count <= 50:
        return "11-50"
    if count <= 200:
        return "51-200"
    return "201+"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--input-dir", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--batch-size", type=int, default=1_000)
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    if args.batch_size < 1:
        raise SystemExit("--batch-size must be positive")
    base = OUT_DIR / "runs" / args.run_id
    input_dir = args.input_dir or base / "phrasing_input_shards"
    out_dir = args.out_dir or base / "step4_overall_lexical"
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = out_dir / "record_metrics.parts"
    final = out_dir / "record_metrics.parquet"
    complete = out_dir / "record_metrics.complete.json"
    progress = out_dir / "record_metrics.progress.json"
    log_path = out_dir / "record_metrics.run.log"
    if args.overwrite:
        if final.exists(): final.unlink()
        for path in (complete, progress, log_path):
            if path.exists(): path.unlink()
        if parts.exists(): shutil.rmtree(parts)
    elif final.exists() or complete.exists() or parts.exists():
        raise SystemExit("Output state exists; pass --overwrite to restart safely")
    parts.mkdir(parents=True, exist_ok=True)

    def log(message: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as handle: handle.write(line + "\n")

    counters = {view: Counter() for view in VIEWS}
    total_rows = 0
    part_number = 0
    started = time.time()
    for shard in range(16):
        path = str(input_dir / f"shard={shard}" / "*.parquet").replace("\\", "/")
        con = duckdb.connect()
        con.execute("SET threads=1")
        con.execute("SET preserve_insertion_order=false")
        con.execute(f"SELECT file_sha, fm_description, body_prose, cohort FROM read_parquet('{path}') ORDER BY file_sha")
        try:
            while True:
                rows = con.fetchmany(args.batch_size)
                if not rows: break
                records = []
                for file_sha, description, body, cohort in rows:
                    desc = tokenize(description)
                    body_tokens = tokenize(body)
                    views = {"description": desc, "body_prose": body_tokens, "combined": desc + body_tokens}
                    for view, tokens in views.items():
                        token_count, type_count, ttr = text_stats(tokens)
                        records.append({
                            "file_sha": file_sha,
                            "cohort": cohort,
                            "view": view,
                            "token_count": token_count,
                            "type_count": type_count,
                            "ttr": ttr,
                            "length_bucket": bucket(token_count),
                        })
                        counters[view].update(tokens)
                part_path = parts / f"part-{part_number:06d}.parquet"
                pq.write_table(pa.Table.from_pylist(records), part_path, compression="zstd")
                part_number += 1
                total_rows += len(rows)
                progress.write_text(json.dumps({
                    "run_id": args.run_id, "phrasing_version": PHRASING_VERSION,
                    "status": "running", "shard": shard, "rows_completed": total_rows,
                    "parts_completed": part_number, "updated_epoch": time.time(),
                }, indent=2) + "\n", encoding="utf-8")
        finally:
            con.close()
        log(f"completed shard={shard + 1}/16 rows={total_rows:,}")

    temp = final.with_suffix(final.suffix + ".tmp")
    if temp.exists(): temp.unlink()
    merge = duckdb.connect(); merge.execute("SET threads=1")
    glob = str(parts / "part-*.parquet").replace("\\", "/")
    temp_path = str(temp).replace("\\", "/")
    merge.execute(f"COPY (SELECT * FROM read_parquet('{glob}')) TO '{temp_path}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    check = merge.execute(f"SELECT COUNT(DISTINCT file_sha), COUNT(*) FROM read_parquet('{temp_path}')").fetchone()
    base_metrics = merge.execute(f"""
      SELECT view, COUNT(*)::BIGINT AS n_records,
             COUNT(*) FILTER (WHERE token_count > 0)::BIGINT AS n_nonempty,
             AVG(token_count) AS token_count_mean, MEDIAN(token_count) AS token_count_median,
             QUANTILE_CONT(token_count, 0.25) AS token_count_p25, QUANTILE_CONT(token_count, 0.75) AS token_count_p75,
             AVG(type_count) AS type_count_mean, MEDIAN(type_count) AS type_count_median,
             AVG(ttr) AS ttr_mean, MEDIAN(ttr) AS ttr_median,
             QUANTILE_CONT(ttr, 0.25) AS ttr_p25, QUANTILE_CONT(ttr, 0.75) AS ttr_p75
      FROM read_parquet('{temp_path}') GROUP BY 1 ORDER BY 1
    """).df()
    buckets = merge.execute(f"""
      SELECT view, length_bucket, COUNT(*)::BIGINT AS n_records,
             AVG(ttr) AS ttr_mean, MEDIAN(ttr) AS ttr_median
      FROM read_parquet('{temp_path}') GROUP BY 1, 2 ORDER BY 1, 2
    """).df()
    merge.close()
    if check != (total_rows, total_rows * 3):
        raise SystemExit(f"final count check failed: distinct={check[0]} rows={check[1]} expected={total_rows}/{total_rows * 3}")
    temp.replace(final)
    base_metrics.to_csv(out_dir / "view_summary.csv", index=False)
    buckets.to_csv(out_dir / "length_bucket_summary.csv", index=False)

    top_rows = []
    for view, counter in counters.items():
        total_tokens = sum(counter.values())
        unique_tokens = len(counter)
        for k in (1, 5, 10, 50, 100, 500, 1000):
            covered = sum(value for _, value in counter.most_common(k))
            top_rows.append({"view": view, "top_k": k, "unique_tokens": unique_tokens, "total_tokens": total_tokens, "tokens_covered": covered, "share": covered / total_tokens if total_tokens else None})
    pd.DataFrame(top_rows).to_csv(out_dir / "top_token_coverage.csv", index=False)
    state = {
        "run_id": args.run_id, "phrasing_version": PHRASING_VERSION,
        "status": "complete", "representatives": total_rows,
        "feature_rows": total_rows * 3, "parts": part_number,
        "elapsed_seconds": round(time.time() - started, 2),
        "outputs": ["record_metrics.parquet", "view_summary.csv", "length_bucket_summary.csv", "top_token_coverage.csv"],
    }
    complete.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    progress.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    log(f"complete representatives={total_rows:,} feature_rows={total_rows * 3:,}")
    print(json.dumps(state, indent=2))


if __name__ == "__main__": main()
