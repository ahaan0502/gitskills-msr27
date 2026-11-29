#!/usr/bin/env python3
"""E5 Step 7: primary topic growth and available aggregate sensitivities."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]
SUPPORT_THRESHOLD = 0.01
GROWTH_DELTA_THRESHOLD = 0.01


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--embedding", type=Path, default=None)
    ap.add_argument("--cluster-dir", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--batch-rows", type=int, default=10000)
    args = ap.parse_args()
    embedding = args.embedding or Path("outputs") / "runs" / args.run_id / "embeddings_body_prose.parquet"
    cluster_dir = args.cluster_dir or Path("outputs") / "runs" / args.run_id / "step5_clusters"
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step7_topic_growth"
    out.mkdir(parents=True, exist_ok=True)
    centers = np.load(cluster_dir / "primary_k64_seed17_centers.npz")["centers"].astype(np.float32)
    if centers.shape != (64, 384):
        raise SystemExit(f"Unexpected primary center shape: {centers.shape}")
    emb = str(embedding).replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=4")
    reader = con.sql(f"""
        SELECT cohort, body_language, catalog_flag, template_flag, bulk_repo_flag,
               repo_rank, location_class, embedding
        FROM read_parquet('{emb}')
        WHERE embedding IS NOT NULL AND cohort IN ({','.join(repr(c) for c in COHORTS)})
    """).fetch_record_batch(rows_per_batch=args.batch_rows)
    counts: dict[tuple[str, str, int], int] = defaultdict(int)
    denominators: dict[tuple[str, str], int] = defaultdict(int)
    total_rows = 0
    for batch in reader:
        data = batch.to_pydict()
        vectors = np.asarray(data["embedding"], dtype=np.float32)
        labels = np.argmax(vectors @ centers.T, axis=1)
        for index, cluster_id in enumerate(labels.tolist()):
            cohort = data["cohort"][index]
            body_language = data["body_language"][index]
            catalog = bool(data["catalog_flag"][index])
            template = bool(data["template_flag"][index])
            bulk = bool(data["bulk_repo_flag"][index])
            repo_rank = data["repo_rank"][index]
            location = data["location_class"][index] or "unknown"
            populations = {
                "primary": True,
                "no_catalog_template_bulk": not (catalog or template or bulk),
                "repo_rank_le_5": repo_rank is not None and repo_rank <= 5,
                "repo_rank_le_10": repo_rank is not None and repo_rank <= 10,
                "body_language_known": body_language is not None,
                f"location_{location}": True,
            }
            for population, included in populations.items():
                if included:
                    denominators[(population, cohort)] += 1
                    counts[(population, cohort, int(cluster_id))] += 1
            total_rows += 1
    con.close()
    prevalence: list[dict[str, object]] = []
    for (population, cohort, cluster_id), count in sorted(counts.items()):
        denominator = denominators[(population, cohort)]
        prevalence.append({"run_id": args.run_id, "population": population, "cohort": cohort, "cluster_id": cluster_id, "count": count, "denominator": denominator, "share": count / denominator})
    pq.write_table(pa.Table.from_pylist(prevalence), out / "cluster_prevalence.parquet", compression="zstd")

    growth: list[dict[str, object]] = []
    primary_shares = {(row["cohort"], row["cluster_id"]): row["share"] for row in prevalence if row["population"] == "primary"}
    for cluster_id in range(64):
        shares = np.asarray([primary_shares.get((cohort, cluster_id), 0.0) for cohort in COHORTS], dtype=np.float64)
        slope = float(np.polyfit(np.arange(len(COHORTS)), shares, 1)[0])
        support = int(np.count_nonzero(shares >= SUPPORT_THRESHOLD))
        first = float(shares[0]); last = float(shares[-1]); delta = last - first
        if support >= 8 and abs(delta) < GROWTH_DELTA_THRESHOLD:
            category = "persistent"
        elif delta >= GROWTH_DELTA_THRESHOLD and slope > 0:
            category = "rising"
        elif delta <= -GROWTH_DELTA_THRESHOLD and slope < 0:
            category = "declining"
        elif np.all(shares[:6] < SUPPORT_THRESHOLD) and np.all(shares[6:] >= SUPPORT_THRESHOLD):
            category = "newly_observed"
        else:
            category = "mixed_or_low_support"
        growth.append({"run_id": args.run_id, "population": "primary", "cluster_id": cluster_id, "first_share": first, "last_share": last, "share_delta": delta, "linear_slope_per_cohort": slope, "cohorts_at_or_above_1pct": support, "growth_category": category})
    pq.write_table(pa.Table.from_pylist(growth), out / "topic_growth.parquet", compression="zstd")
    denominator_rows = [{"run_id": args.run_id, "population": population, "cohort": cohort, "denominator": denominator} for (population, cohort), denominator in sorted(denominators.items())]
    pq.write_table(pa.Table.from_pylist(denominator_rows), out / "sensitivity_denominators.parquet", compression="zstd")
    category_counts: dict[str, int] = defaultdict(int)
    for row in growth:
        category_counts[str(row["growth_category"])] += 1
    denominator_totals: dict[str, int] = defaultdict(int)
    for row in denominator_rows:
        denominator_totals[str(row["population"])] += int(row["denominator"])
    result = {"run_id": args.run_id, "status": "complete", "primary_rows_assigned": total_rows, "cluster_count": 64, "support_threshold": SUPPORT_THRESHOLD, "growth_delta_threshold": GROWTH_DELTA_THRESHOLD, "growth_category_counts": dict(sorted(category_counts.items())), "population_cohort_denominator_totals": dict(sorted(denominator_totals.items())), "populations": sorted({row["population"] for row in prevalence}), "deferred_sensitivities": ["description_only", "combined_description_body", "copy_inclusive_occurrences"], "outputs": ["cluster_prevalence.parquet", "topic_growth.parquet", "sensitivity_denominators.parquet"]}
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
