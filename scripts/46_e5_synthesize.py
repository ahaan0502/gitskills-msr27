#!/usr/bin/env python3
"""E5 Step 8: aggregate-only synthesis of the primary semantic-diversity run."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--step6-dir", type=Path, default=None)
    ap.add_argument("--step7-dir", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    step6 = args.step6_dir or Path("outputs") / "runs" / args.run_id / "step6_cohort_diversity"
    step7 = args.step7_dir or Path("outputs") / "runs" / args.run_id / "step7_topic_growth"
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step8_synthesis"
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(); con.execute("SET threads=4")
    distance = con.execute(f"""
        SELECT relation, cohort_a, cohort_b, pair_budget, exact_pairs, mean, median, q10, q25, q75, q90
        FROM read_parquet('{str(step6 / 'pairwise_distance_summary.parquet').replace('\\', '/')}')
    """).fetchall()
    within = next(row for row in distance if row[0] == "within_all_cohorts")
    between = [row for row in distance if row[0] == "between_cohort"]
    concentration = con.execute(f"""
        SELECT AVG(normalized_entropy), MIN(normalized_entropy), MAX(normalized_entropy),
               AVG(effective_cluster_count), MIN(clusters_for_80pct), MAX(clusters_for_80pct)
        FROM read_parquet('{str(step6 / 'cohort_cluster_concentration.parquet').replace('\\', '/')}')
        WHERE k=64 AND seed=17
    """).fetchone()
    growth = con.execute(f"""
        SELECT growth_category, COUNT(*)::BIGINT
        FROM read_parquet('{str(step7 / 'topic_growth.parquet').replace('\\', '/')}')
        GROUP BY growth_category ORDER BY growth_category
    """).fetchall()
    sensitivity = con.execute(f"""
        SELECT population, SUM(denominator)::BIGINT
        FROM read_parquet('{str(step7 / 'sensitivity_denominators.parquet').replace('\\', '/')}')
        GROUP BY population ORDER BY population
    """).fetchall()
    con.close()
    result = {
        "run_id": args.run_id,
        "status": "complete",
        "primary_distance_summary": {
            "within_all_cohorts": {"pairs": within[3], "exact": within[4], "mean": within[5], "median": within[6], "q10": within[7], "q25": within[8], "q75": within[9], "q90": within[10]},
            "between_cohort_pair_count": len(between),
            "between_pair_budget": between[0][3] if between else None,
            "between_median_range": [min(row[6] for row in between), max(row[6] for row in between)] if between else None,
        },
        "primary_k64_seed17_concentration": {"mean_normalized_entropy": concentration[0], "min_normalized_entropy": concentration[1], "max_normalized_entropy": concentration[2], "mean_effective_cluster_count": concentration[3], "min_clusters_for_80pct": concentration[4], "max_clusters_for_80pct": concentration[5]},
        "growth_category_counts": {row[0]: row[1] for row in growth},
        "sensitivity_denominator_totals": {row[0]: row[1] for row in sensitivity},
        "limitations": ["The primary model is seed-sensitive: k=64 ARI stability was approximately 0.27-0.28.", "The July 2026 cohort is partial.", "Embeddings represent model similarity, not validated human topics, causality, authorship, or semantic equivalence.", "Description-only, combined-view, and copy-inclusive sensitivities were deferred because those embeddings were not materialized.", "Cluster growth categories depend on the fixed k=64 partition and preregistered support/delta thresholds."],
    }
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
