#!/usr/bin/env python3
"""E6 Step 1: freeze primary inputs, contracts, and child-run identities."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb


def count_rows(con: duckdb.DuckDBPyConnection, path: Path) -> int | None:
    if not path.exists():
        return None
    return int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{str(path).replace(chr(92), '/') }')").fetchone()[0])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E6-r01-integration")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step1_freeze"
    out.mkdir(parents=True, exist_ok=True)
    roots = {
        "skills": Path("outputs/skills.parquet"),
        "skills_flags": Path("outputs/skills_flags.parquet"),
        "e1_language": Path("outputs/e1_language.parquet"),
        "e2_classifications": Path("outputs/e2_authorship_classifications.parquet"),
        "e3_structural": Path("outputs/runs/E3-r01-primary/structural_features.parquet"),
        "e4_phrasing": Path("outputs/runs/E4-r01-primary/phrasing_features.parquet"),
        "e5_embeddings": Path("outputs/runs/E5-r01-primary/embeddings_body_prose.parquet"),
        "e5_clusters": Path("outputs/runs/E5-r01-primary/step5_clusters/training_assignments.parquet"),
        "e5_diversity": Path("outputs/runs/E5-r01-primary/step6_cohort_diversity/cohort_cluster_concentration.parquet"),
        "e5_growth": Path("outputs/runs/E5-r01-primary/step7_topic_growth/topic_growth.parquet"),
    }
    con = duckdb.connect(); con.execute("SET threads=4")
    availability = {name: {"path": str(path), "exists": path.exists(), "rows": count_rows(con, path)} for name, path in roots.items()}
    e2_class_counts = None
    if roots["e2_classifications"].exists():
        e2_class_counts = con.execute(f"SELECT authorship_class_lower, COUNT(*)::BIGINT FROM read_parquet('{str(roots['e2_classifications']).replace(chr(92), '/') }') GROUP BY authorship_class_lower ORDER BY authorship_class_lower").fetchall()
    con.close()
    missing = [name for name, item in availability.items() if not item["exists"]]
    child_runs = []
    for experiment in ("E3", "E4", "E5"):
        for number, purpose in ((2, "authorship"), (3, "language"), (4, "joint")):
            child_runs.append({"run_id": f"{experiment}-r{number:02d}-e6-{purpose}", "experiment": experiment, "parent_run": f"{experiment}-r01-primary", "purpose": purpose, "status": "planned"})
    result = {
        "run_id": args.run_id,
        "status": "complete" if not missing else "blocked_missing_input",
        "project_plan_contract": "E6 integrates E2 authorship, E1 language, and E3-E5 primary outputs without changing primary representations.",
        "availability": availability,
        "missing_inputs": missing,
        "e2_lower_class_counts": e2_class_counts,
        "cohort_contract": {"cohorts": ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"], "july_partial": True},
        "cell_rules": {"descriptive_minimum_overall": 50, "inferential_minimum_per_cohort": 30, "minimum_eligible_cohorts": 6, "small_cells": "retained in denominators and excluded from regressions"},
        "authorship_contract": {"primary": "E2 validated explicit lower-bound creation and maintenance classes", "unknown_policy": "unknown and ambiguous are not human-like", "upper_bound": "theoretical ceiling only; not a row-level regression class"},
        "language_contract": "E1 named language classes; no silent translation or pooling",
        "child_runs": child_runs,
        "regression_formula_version": "e6-cohort-interactions-v1",
        "privacy_contract": "aggregate outputs only; no raw skill text, identities, repository names, raw messages, or identifying n-grams",
    }
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if missing:
        raise SystemExit("E6 Step 1 missing required inputs")


if __name__ == "__main__":
    main()
