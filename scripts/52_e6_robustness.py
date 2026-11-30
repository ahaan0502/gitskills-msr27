#!/usr/bin/env python3
"""E6 Step 6: aggregate robustness populations for E3-E5."""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", type=Path, default=Path("outputs/runs/E6-r01-integration/step6_robustness"))
    ap.add_argument("--batch-rows", type=int, default=10000)
    args = ap.parse_args(); args.out_dir.mkdir(parents=True, exist_ok=True)
    root = Path("outputs/runs"); join = str(root / "E6-r01-integration/step2_join_audit/e6_representative_join.parquet").replace("\\", "/")
    e3 = str(root / "E3-r01-primary/structural_features.parquet").replace("\\", "/")
    e4 = str(root / "E4-r01-primary/phrasing_features.parquet").replace("\\", "/")
    artifacts = str(Path("data/raw/artifacts/*.parquet")).replace("\\", "/")
    con = duckdb.connect(); con.execute("SET threads=4"); con.execute("SET preserve_insertion_order=false")
    cohort_sql = ",".join(repr(c) for c in COHORTS)
    populations = {
        "primary": "TRUE",
        "exclude_catalog": "NOT j.catalog_flag",
        "exclude_template": "NOT j.template_flag",
        "exclude_bulk": "NOT j.bulk_repo_flag",
        "exclude_all_flags": "NOT j.catalog_flag AND NOT j.template_flag AND NOT j.bulk_repo_flag",
        "repo_rank_le_5": "j.repo_rank <= 5",
        "repo_rank_le_10": "j.repo_rank <= 10",
        "repo_rank_le_50": "j.repo_rank <= 50",
        "location_canonical": "j.location_class = 'canonical'",
        "location_skills_dir": "j.location_class = 'skills-dir'",
        "location_other": "j.location_class NOT IN ('canonical', 'skills-dir')",
        "history_complete": "j.history_quality = 'complete'",
        "dated_history_complete": "j.cohort IN (" + cohort_sql + ") AND j.history_quality = 'complete'",
    }
    rows = []
    for name, predicate in populations.items():
        q = f"""
        SELECT '{name}' AS population, j.cohort, COUNT(*)::BIGINT AS n_units,
               COUNT(DISTINCT j.file_sha)::BIGINT AS n_distinct,
               AVG(s.body_words) AS e3_mean_body_words, AVG(s.n_headings) AS e3_mean_headings,
               AVG(p.body_ttr) AS e4_mean_body_ttr, AVG(p.description_ttr) AS e4_mean_description_ttr
        FROM read_parquet('{join}') j
        LEFT JOIN read_parquet('{e3}') s USING (file_sha)
        LEFT JOIN read_parquet('{e4}') p USING (file_sha)
        WHERE {predicate} AND j.cohort IN ({cohort_sql})
        GROUP BY j.cohort ORDER BY j.cohort
        """
        rows.extend(con.execute(q).fetchdf().to_dict("records"))
    copy_q = f"""
    SELECT 'copy_inclusive' AS population, j.cohort, COUNT(*)::BIGINT AS n_units,
           COUNT(DISTINCT j.file_sha)::BIGINT AS n_distinct,
           AVG(s.body_words) AS e3_mean_body_words, AVG(s.n_headings) AS e3_mean_headings,
           AVG(p.body_ttr) AS e4_mean_body_ttr, AVG(p.description_ttr) AS e4_mean_description_ttr
    FROM read_parquet('{artifacts}') a JOIN read_parquet('{join}') j USING (file_sha)
    LEFT JOIN read_parquet('{e3}') s USING (file_sha) LEFT JOIN read_parquet('{e4}') p USING (file_sha)
    WHERE j.cohort IN ({cohort_sql}) GROUP BY j.cohort ORDER BY j.cohort
    """
    rows.extend(con.execute(copy_q).fetchdf().to_dict("records"))
    # E2 expanded markers are empirically identical to the explicit lower bound in this snapshot.
    for row in list(rows):
        if row["population"] == "primary":
            expanded = dict(row); expanded["population"] = "expanded_markers_equivalent_to_primary"; rows.append(expanded)
    pq.write_table(pa.Table.from_pylist(rows), args.out_dir / "e3_e4_population_summaries.parquet", compression="zstd")
    e5 = str(root / "E5-r01-primary/embeddings_body_prose.parquet").replace("\\", "/")
    centers = np.load(root / "E5-r01-primary/step5_clusters/primary_k64_seed17_centers.npz")["centers"].astype(np.float32)
    reader = con.sql(f"SELECT j.cohort, j.catalog_flag, j.template_flag, j.bulk_repo_flag, j.repo_rank, j.location_class, j.history_quality, e.embedding FROM read_parquet('{join}') j JOIN read_parquet('{e5}') e USING (file_sha) WHERE j.cohort IN ({cohort_sql}) AND e.embedding IS NOT NULL").fetch_record_batch(rows_per_batch=args.batch_rows)
    cluster_counts = defaultdict(int); denoms = defaultdict(int)
    for batch in reader:
        d = batch.to_pydict(); labels = np.argmax(np.asarray(d["embedding"], dtype=np.float32) @ centers.T, axis=1)
        for i, label in enumerate(labels.tolist()):
            base = {"primary": True, "exclude_catalog": not d["catalog_flag"][i], "exclude_template": not d["template_flag"][i], "exclude_bulk": not d["bulk_repo_flag"][i], "exclude_all_flags": not (d["catalog_flag"][i] or d["template_flag"][i] or d["bulk_repo_flag"][i]), "repo_rank_le_5": d["repo_rank"][i] is not None and d["repo_rank"][i] <= 5, "repo_rank_le_10": d["repo_rank"][i] is not None and d["repo_rank"][i] <= 10, "repo_rank_le_50": d["repo_rank"][i] is not None and d["repo_rank"][i] <= 50, "location_canonical": d["location_class"][i] == "canonical", "location_skills_dir": d["location_class"][i] == "skills-dir", "location_other": d["location_class"][i] not in ("canonical", "skills-dir"), "history_complete": d["history_quality"][i] == "complete", "dated_history_complete": d["history_quality"][i] == "complete", "expanded_markers_equivalent_to_primary": True}
            for population, included in base.items():
                if included: cluster_counts[(population, d["cohort"][i], int(label))] += 1; denoms[(population, d["cohort"][i])] += 1
    e5_rows = []
    for (population, cohort, _), _count in sorted(cluster_counts.items()):
        if (population, cohort, 0) not in cluster_counts: continue
    for population, cohort in sorted(denoms):
        counts = np.asarray([cluster_counts[(population, cohort, cluster)] for cluster in range(64)], dtype=float); shares = counts[counts > 0] / denoms[(population, cohort)]; entropy = float(-np.sum(shares * np.log(shares)))
        e5_rows.append({"population": population, "cohort": cohort, "n_units": denoms[(population, cohort)], "e5_normalized_entropy": entropy / math.log(64), "e5_effective_cluster_count": math.exp(entropy)})
    pq.write_table(pa.Table.from_pylist(e5_rows), args.out_dir / "e5_population_summaries.parquet", compression="zstd")
    summary = {"status": "complete", "populations": sorted({r["population"] for r in rows}), "e5_populations": sorted({r["population"] for r in e5_rows}), "cohorts": COHORTS, "copy_inclusive": "E3/E4 computed from all artifact occurrences; E5 copy-inclusive is deferred because the primary embedding table is representative-keyed and no occurrence-level vector duplication is materialized.", "expanded_markers": "E2 expanded classification equals explicit lower bound in the frozen snapshot; represented as an equivalence row, not a new empirical class."}
    (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8"); con.close(); print(json.dumps(summary, indent=2))


if __name__ == "__main__": main()
