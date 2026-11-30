#!/usr/bin/env python3
"""E6 Step 7: aggregate cross-experiment integration of corrected joint models."""
from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq


ROOT = Path("outputs/runs/E6-r01-integration/step7_integration")


def read(path: Path) -> list[dict[str, object]]:
    return pq.read_table(path).to_pylist()


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    inputs = {
        "E3": Path("outputs/runs/E3-r04-e6-joint/cohort_model_coefficients.parquet"),
        "E4": Path("outputs/runs/E4-r04-e6-joint/cohort_model_coefficients.parquet"),
        "E5": Path("outputs/runs/E5-r04-e6-joint/cohort_model_coefficients.parquet"),
    }
    outcomes = {"E3": "e3_mean_body_words", "E4": "e4_mean_body_ttr", "E5": "e5_normalized_entropy"}
    rows: list[dict[str, object]] = []
    for experiment, path in inputs.items():
        for row in read(path):
            if row["outcome"] != outcomes[experiment]:
                continue
            term = str(row["term"])
            if "cohort_x_creation_x_language" not in term and "cohort_x_maintenance_x_language" not in term:
                continue
            rows.append({"experiment": experiment, "outcome": row["outcome"], "term_family": "creation_x_language" if "creation_x_language" in term else "maintenance_x_language", "term": term, "estimate": row["estimate"], "p_value": row["p_value"], "fdr_p_value": row["fdr_p_value"], "direction": "positive" if row["estimate"] > 0 else ("negative" if row["estimate"] < 0 else "zero"), "fdr_significant": bool(row["fdr_p_value"] < 0.05)})
    pq.write_table(pa.Table.from_pylist(rows), ROOT / "joint_interaction_coefficients.parquet", compression="zstd")
    by_experiment = []
    for experiment in inputs:
        subset = [r for r in rows if r["experiment"] == experiment]
        by_experiment.append({"experiment": experiment, "outcome": outcomes[experiment], "interaction_terms": len(subset), "positive_terms": sum(r["direction"] == "positive" for r in subset), "negative_terms": sum(r["direction"] == "negative" for r in subset), "fdr_significant_terms": sum(r["fdr_significant"] for r in subset)})
    integration = {
        "status": "complete",
        "method": "cross-experiment comparison of corrected E6 joint cohort x authorship x language coefficients; no raw text or identifying metadata",
        "experiments": by_experiment,
        "interpretation": {
            "structural": "E3 mean body words",
            "phrasing": "E4 mean body TTR",
            "semantic": "E5 normalized entropy",
            "causal_claim": False,
            "trend_claim": "Coefficient signs describe conditional associations; they do not establish causal authorship or language effects.",
        },
        "limitations": [
            "The joint models use aggregate cohort-by-stratum cells and the n>=30 cell rule.",
            "Language coverage and history missingness are uneven; unknown language/history remain explicit.",
            "E5 copy-inclusive entropy is deferred because embeddings are representative-keyed.",
            "The E6 dated population is a restricted, non-census population because E0 date coverage is uneven.",
            "E3-E5 reuse their primary feature, phrasing, embedding, and cluster representations.",
        ],
    }
    (ROOT / "summary.json").write_text(json.dumps(integration, indent=2) + "\n", encoding="utf-8")
    (ROOT / "complete.json").write_text(json.dumps({"status": "complete", "step": 7}) + "\n", encoding="utf-8")
    print(json.dumps(integration, indent=2))


if __name__ == "__main__":
    main()
