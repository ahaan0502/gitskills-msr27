#!/usr/bin/env python3
"""E4-r01 Step 5: two-pass parallel cohort lexical and n-gram analysis."""
from __future__ import annotations

import argparse
import heapq
import json
import math
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pandas as pd

from gitskills.config import OUT_DIR
from gitskills.phrasing import PHRASING_VERSION, tokenize


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]
VIEWS = ("description", "body_prose", "combined")


class SpaceSaving:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.counts: dict[str, int] = {}
        self.errors: dict[str, int] = {}
        self.heap: list[tuple[int, str]] = []

    def offer(self, value: str) -> None:
        if value in self.counts:
            self.counts[value] += 1
            heapq.heappush(self.heap, (self.counts[value], value))
        elif len(self.counts) < self.capacity:
            self.counts[value] = 1
            self.errors[value] = 0
            heapq.heappush(self.heap, (1, value))
        else:
            while self.heap and self.counts.get(self.heap[0][1]) != self.heap[0][0]:
                heapq.heappop(self.heap)
            minimum, old = heapq.heappop(self.heap)
            del self.counts[old]
            del self.errors[old]
            self.counts[value] = minimum + 1
            self.errors[value] = minimum
            heapq.heappush(self.heap, (minimum + 1, value))


def worker_candidates(shard: int, input_path: str, result_path: str, status_path: str, cap: int, batch_size: int) -> dict[str, object]:
    sketches: dict[tuple[str, str, int], SpaceSaving] = {}
    processed = 0
    Path(status_path).write_text(json.dumps({"shard": shard, "phase": "candidates", "status": "running", "processed": 0, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    con = duckdb.connect(); con.execute("SET threads=1"); con.execute("SET preserve_insertion_order=false")
    con.execute(f"SELECT fm_description, body_prose, cohort FROM read_parquet('{input_path}')")
    try:
        while True:
            rows = con.fetchmany(batch_size)
            if not rows: break
            for description, body, cohort in rows:
                if cohort not in COHORTS: continue
                desc = tokenize(description); body_tokens = tokenize(body)
                for view, tokens in (("description", desc), ("body_prose", body_tokens), ("combined", desc + body_tokens)):
                    for n in (1, 2, 3):
                        key = (cohort, view, n)
                        sketch = sketches.setdefault(key, SpaceSaving(cap))
                        for i in range(len(tokens) - n + 1): sketch.offer(" ".join(tokens[i:i + n]))
                processed += 1
            if processed % batch_size == 0:
                Path(status_path).write_text(json.dumps({"shard": shard, "phase": "candidates", "status": "running", "processed": processed, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    finally:
        con.close()
    output = []
    for (cohort, view, n), sketch in sketches.items():
        for gram, count in sketch.counts.items():
            output.append({"cohort": cohort, "view": view, "n": n, "ngram": gram, "estimated_count": count, "estimate_error": sketch.errors[gram]})
    pd.DataFrame(output).to_parquet(result_path, index=False)
    result = {"shard": shard, "phase": "candidates", "status": "complete", "processed": processed, "candidate_rows": len(output), "updated_epoch": time.time()}
    Path(status_path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def worker_exact(shard: int, input_path: str, result_path: str, status_path: str, manifest_path: str, batch_size: int) -> dict[str, object]:
    manifest = pd.read_parquet(manifest_path)
    candidates: dict[tuple[str, str, int], set[str]] = defaultdict(set)
    for row in manifest.itertuples(index=False): candidates[(row.cohort, row.view, int(row.n))].add(row.ngram)
    occurrence: dict[tuple[str, str, int], Counter[str]] = defaultdict(Counter)
    document_frequency: dict[tuple[str, str, int], Counter[str]] = defaultdict(Counter)
    processed = 0
    Path(status_path).write_text(json.dumps({"shard": shard, "phase": "exact", "status": "running", "processed": 0, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    con = duckdb.connect(); con.execute("SET threads=1"); con.execute("SET preserve_insertion_order=false")
    con.execute(f"SELECT fm_description, body_prose, cohort FROM read_parquet('{input_path}')")
    try:
        while True:
            rows = con.fetchmany(batch_size)
            if not rows: break
            for description, body, cohort in rows:
                if cohort not in COHORTS: continue
                desc = tokenize(description); body_tokens = tokenize(body)
                for view, tokens in (("description", desc), ("body_prose", body_tokens), ("combined", desc + body_tokens)):
                    for n in (1, 2, 3):
                        key = (cohort, view, n); wanted = candidates[key]
                        if not wanted: continue
                        grams = [" ".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]
                        hits = [gram for gram in grams if gram in wanted]
                        if hits:
                            occurrence[key].update(hits); document_frequency[key].update(set(hits))
                processed += 1
            if processed % batch_size == 0:
                Path(status_path).write_text(json.dumps({"shard": shard, "phase": "exact", "status": "running", "processed": processed, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    finally:
        con.close()
    output = []
    for key, counter in occurrence.items():
        cohort, view, n = key
        for gram, count in counter.items(): output.append({"cohort": cohort, "view": view, "n": n, "ngram": gram, "occurrence_count": int(count), "document_frequency": int(document_frequency[key][gram])})
    pd.DataFrame(output).to_parquet(result_path, index=False)
    result = {"shard": shard, "phase": "exact", "status": "complete", "processed": processed, "result_rows": len(output), "updated_epoch": time.time()}
    Path(status_path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def run_workers(args: argparse.Namespace, phase: str, input_dir: Path, result_dir: Path, status_dir: Path, manifest: Path | None = None) -> list[dict[str, object]]:
    script = str(Path(__file__).resolve()); pending = list(range(16)); active: dict[int, subprocess.Popen[str]] = {}; results = []
    while pending or active:
        while pending and len(active) < args.workers:
            shard = pending.pop(0); result_path = result_dir / f"{phase}-shard-{shard:02d}.parquet"; status_path = status_dir / f"{phase}-shard-{shard:02d}.json"
            command = [sys.executable, script, "--run-id", args.run_id, "--input-dir", str(input_dir), "--batch-size", str(args.batch_size), "--workers", str(args.workers), "--worker-phase", phase, "--worker-shard", str(shard), "--worker-result", str(result_path), "--worker-status", str(status_path), "--candidate-cap", str(args.candidate_cap)]
            if manifest is not None: command.extend(["--manifest", str(manifest)])
            active[shard] = subprocess.Popen(command, cwd=str(Path(__file__).resolve().parents[1]), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        time.sleep(5)
        for shard, process in list(active.items()):
            if process.poll() is None: continue
            stderr = process.stderr.read() if process.stderr else ""
            if process.returncode != 0: raise SystemExit(f"{phase} shard {shard} failed: {stderr[-4000:]}")
            status = json.loads((status_dir / f"{phase}-shard-{shard:02d}.json").read_text(encoding="utf-8")); results.append(status); del active[shard]
        total = sum(int(row["processed"]) for row in results)
        (status_dir.parent / "progress.json").write_text(json.dumps({"run_id": args.run_id, "phase": phase, "status": "running", "workers": args.workers, "completed_shards": len(results), "representatives_processed": total, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary"); ap.add_argument("--input-dir", type=Path, default=None); ap.add_argument("--record-metrics", type=Path, default=None); ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--candidate-cap", type=int, default=10_000); ap.add_argument("--min-doc-frequency", type=int, default=50); ap.add_argument("--batch-size", type=int, default=1_000); ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--worker-phase", choices=["candidates", "exact"], default=None); ap.add_argument("--worker-shard", type=int, default=None); ap.add_argument("--worker-result", type=Path, default=None); ap.add_argument("--worker-status", type=Path, default=None); ap.add_argument("--manifest", type=Path, default=None); ap.add_argument("--resume-candidates", action="store_true"); ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args(); base = OUT_DIR / "runs" / args.run_id; input_dir = args.input_dir or base / "phrasing_input_shards"; record_metrics = args.record_metrics or base / "step4_overall_lexical" / "record_metrics.parquet"; out_dir = args.out_dir or base / "step5_cohort_ngrams"
    if args.worker_phase:
        if args.worker_shard is None or args.worker_result is None or args.worker_status is None: raise SystemExit("worker arguments missing")
        input_path = str(input_dir / f"shard={args.worker_shard}" / "*.parquet").replace("\\", "/")
        result = worker_candidates(args.worker_shard, input_path, str(args.worker_result), str(args.worker_status), args.candidate_cap, args.batch_size) if args.worker_phase == "candidates" else worker_exact(args.worker_shard, input_path, str(args.worker_result), str(args.worker_status), str(args.manifest), args.batch_size)
        print(json.dumps(result)); return
    out_dir.mkdir(parents=True, exist_ok=True); result_dir = out_dir / "worker_results"; status_dir = out_dir / "worker_status"; result_dir.mkdir(exist_ok=True); status_dir.mkdir(exist_ok=True)
    if args.overwrite:
        for path in out_dir.glob("*.json"): path.unlink()
        for path in out_dir.glob("*.csv"): path.unlink()
        for directory in (result_dir, status_dir): shutil.rmtree(directory); directory.mkdir()
    def log(message: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {message}"; print(line, flush=True)
        with (out_dir / "run.log").open("a", encoding="utf-8") as handle: handle.write(line + "\n")
    con = duckdb.connect(); con.execute("SET threads=1"); rm = str(record_metrics).replace("\\", "/")
    lexical = con.execute(f"SELECT cohort, view, COUNT(*)::BIGINT AS n_records, COUNT(*) FILTER (WHERE token_count > 0)::BIGINT AS n_nonempty, AVG(token_count) AS token_count_mean, MEDIAN(token_count) AS token_count_median, QUANTILE_CONT(token_count,0.25) AS token_count_p25, QUANTILE_CONT(token_count,0.75) AS token_count_p75, AVG(type_count) AS type_count_mean, MEDIAN(type_count) AS type_count_median, AVG(ttr) AS ttr_mean, MEDIAN(ttr) AS ttr_median FROM read_parquet('{rm}') WHERE cohort IN ({','.join(repr(c) for c in COHORTS)}) GROUP BY 1,2 ORDER BY 1,2").df(); lexical.to_csv(out_dir / "cohort_lexical_summary.csv", index=False); con.close()
    started = time.time()
    if args.resume_candidates:
        candidate_results = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(status_dir.glob("candidates-shard-*.json"))]
        if len(candidate_results) != 16 or not all(row.get("status") == "complete" for row in candidate_results):
            raise SystemExit("--resume-candidates requires 16 completed candidate status files")
        log("resuming from completed candidate shards")
    else:
        log("starting bounded candidate discovery")
        candidate_results = run_workers(args, "candidates", input_dir, result_dir, status_dir)
    candidate_glob = str(result_dir / "candidates-shard-*.parquet").replace("\\", "/"); con = duckdb.connect(); con.execute("SET threads=1")
    manifest = out_dir / "candidate_manifest.parquet"; manifest_path = str(manifest).replace("\\", "/")
    con.execute(f"""
      COPY (
        WITH summed AS (
          SELECT cohort, view, n, ngram, SUM(estimated_count)::BIGINT AS estimated_count
          FROM read_parquet('{candidate_glob}')
          GROUP BY 1, 2, 3, 4
        ), ranked AS (
          SELECT *, ROW_NUMBER() OVER (
            PARTITION BY cohort, view, n
            ORDER BY estimated_count DESC, ngram
          ) AS candidate_rank
          FROM summed
        )
        SELECT cohort, view, n, ngram, estimated_count
        FROM ranked
        WHERE candidate_rank <= {args.candidate_cap}
      ) TO '{manifest_path}' (FORMAT PARQUET, COMPRESSION ZSTD)
    """)
    con.close(); log(f"candidate discovery complete shards={len(candidate_results)}")
    log("starting exact counting for retained candidates")
    exact_results = run_workers(args, "exact", input_dir, result_dir, status_dir, manifest)
    exact_glob = str(result_dir / "exact-shard-*.parquet").replace("\\", "/"); con = duckdb.connect(); con.execute("SET threads=1")
    merged = con.execute(f"SELECT cohort,view,n,ngram,SUM(occurrence_count)::BIGINT AS occurrence_count,SUM(document_frequency)::BIGINT AS document_frequency FROM read_parquet('{exact_glob}') GROUP BY 1,2,3,4").df(); totals = con.execute(f"SELECT cohort,view,SUM(token_count)::DOUBLE AS total_tokens FROM read_parquet('{rm}') WHERE cohort IN ({','.join(repr(c) for c in COHORTS)}) GROUP BY 1,2").df(); con.close(); merged = merged.merge(totals, on=["cohort","view"], how="left"); n_docs = lexical.set_index(["cohort","view"])["n_records"].to_dict(); merged["document_share"] = [r.document_frequency / n_docs[(r.cohort,r.view)] for r in merged.itertuples()]; merged["token_share"] = merged.occurrence_count / merged.total_tokens; candidates = merged[merged.document_frequency >= args.min_doc_frequency].copy(); candidates["candidate_cap"] = args.candidate_cap; candidates["min_doc_frequency"] = args.min_doc_frequency; candidates.to_csv(out_dir / "ngram_candidates.csv", index=False)
    early, late = COHORTS[0], COHORTS[-1]; trends = []
    for (view,n), group in candidates.groupby(["view","n"], sort=True):
        left = group[group.cohort == early].set_index("ngram"); right = group[group.cohort == late].set_index("ngram")
        for gram in set(left.index) | set(right.index):
            l = left.loc[gram] if gram in left.index else None; r = right.loc[gram] if gram in right.index else None; lc = int(l.document_frequency) if l is not None else 0; rc = int(r.document_frequency) if r is not None else 0
            if max(lc,rc) < args.min_doc_frequency: continue
            ls=lc/n_docs[(early,view)]; rs=rc/n_docs[(late,view)]; trends.append({"view":view,"n":n,"ngram":gram,"early_cohort":early,"late_cohort":late,"early_document_frequency":lc,"late_document_frequency":rc,"early_document_share":ls,"late_document_share":rs,"log2_share_ratio_late_over_early":math.log2((rs+1e-9)/(ls+1e-9)),"support_threshold":args.min_doc_frequency})
    trends_df = pd.DataFrame(trends)
    if not trends_df.empty: trends_df["direction"] = trends_df.log2_share_ratio_late_over_early.map(lambda x: "rising" if x>0 else "falling" if x<0 else "stable"); trends_df = trends_df.sort_values(["view","n","log2_share_ratio_late_over_early"], ascending=[True,True,False])
    trends_df.to_csv(out_dir / "ngram_trends.csv", index=False)
    state = {"run_id":args.run_id,"phrasing_version":PHRASING_VERSION,"status":"complete","workers":args.workers,"candidate_cap":args.candidate_cap,"min_doc_frequency":args.min_doc_frequency,"representatives_processed":sum(int(r["processed"]) for r in exact_results),"cohorts":COHORTS,"early_cohort":early,"late_cohort":late,"candidate_rows":len(candidates),"trend_rows":len(trends_df),"outputs":["cohort_lexical_summary.csv","candidate_manifest.parquet","ngram_candidates.csv","ngram_trends.csv"],"elapsed_seconds":round(time.time()-started,2)}
    (out_dir/"complete.json").write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8"); (out_dir/"summary.json").write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8"); (out_dir/"progress.json").write_text(json.dumps(state,indent=2)+"\n",encoding="utf-8"); log(f"complete representatives={state['representatives_processed']:,} candidate_rows={len(candidates):,} trend_rows={len(trends_df):,}")


if __name__ == "__main__": main()
