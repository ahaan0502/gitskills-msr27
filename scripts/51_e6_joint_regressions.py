#!/usr/bin/env python3
"""E6 Step 5: joint authorship/language reruns and cohort regressions."""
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
from scipy.stats import t as student_t


def cls_expr(field: str) -> str:
    return f"CASE WHEN j.{field} THEN 'agent_evidence' WHEN j.authorship_unknown THEN 'unknown_history' ELSE 'no_explicit_agent_evidence' END"


def bh_adjust(pvalues: list[float]) -> list[float]:
    order = np.argsort(pvalues); adjusted = np.empty(len(pvalues), dtype=float); running = 1.0
    for rank in range(len(order) - 1, -1, -1):
        index = int(order[rank]); running = min(running, pvalues[index] * len(pvalues) / (rank + 1)); adjusted[index] = running
    return adjusted.tolist()


def fit_wls(rows: list[dict[str, object]], outcome: str) -> tuple[list[dict[str, object]], dict[str, object]]:
    languages = sorted({str(row["language_class"]) for row in rows})
    creations = sorted({str(row["creation_class"]) for row in rows})
    maintenances = sorted({str(row["maintenance_class"]) for row in rows})
    baseline = {"creation": creations[0], "maintenance": maintenances[0], "language": languages[0]}
    names = ["intercept", "cohort_index"]
    names += [f"creation[{value}]" for value in creations[1:]]
    names += [f"maintenance[{value}]" for value in maintenances[1:]]
    names += [f"language[{value}]" for value in languages[1:]]
    names += [f"cohort_x_creation[{value}]" for value in creations[1:]]
    names += [f"cohort_x_maintenance[{value}]" for value in maintenances[1:]]
    names += [f"cohort_x_language[{value}]" for value in languages[1:]]
    names += [f"cohort_x_creation_x_language[{creation}|{language}]" for creation in creations[1:] for language in languages[1:]]
    names += [f"cohort_x_maintenance_x_language[{maintenance}|{language}]" for maintenance in maintenances[1:] for language in languages[1:]]
    names += ["catalog_share", "template_share", "bulk_share", "canonical_share", "skills_dir_share", "other_location_share", "mean_log_repo_rank"]
    matrix = []
    y = []
    weights = []
    for row in rows:
        time_index = float(row["cohort_index"]); values = [1.0, time_index]
        for value in creations[1:]: values.append(float(row["creation_class"] == value))
        for value in maintenances[1:]: values.append(float(row["maintenance_class"] == value))
        for value in languages[1:]: values.append(float(row["language_class"] == value))
        for value in creations[1:]: values.append(time_index * float(row["creation_class"] == value))
        for value in maintenances[1:]: values.append(time_index * float(row["maintenance_class"] == value))
        for value in languages[1:]: values.append(time_index * float(row["language_class"] == value))
        for creation in creations[1:]:
            for language in languages[1:]: values.append(time_index * float(row["creation_class"] == creation and row["language_class"] == language))
        for maintenance in maintenances[1:]:
            for language in languages[1:]: values.append(time_index * float(row["maintenance_class"] == maintenance and row["language_class"] == language))
        for control in ("catalog_share", "template_share", "bulk_share", "canonical_share", "skills_dir_share", "other_location_share", "mean_log_repo_rank"):
            values.append(float(row.get(control, 0.0)))
        matrix.append(values); y.append(float(row[outcome])); weights.append(float(row["n"]))
    X = np.asarray(matrix); yv = np.asarray(y); w = np.asarray(weights); sqrt_w = np.sqrt(w)
    beta, _, _, _ = np.linalg.lstsq(X * sqrt_w[:, None], yv * sqrt_w, rcond=None)
    residual = yv - X @ beta; df = max(len(yv) - X.shape[1], 1); sigma2 = float(np.sum(w * residual * residual) / df)
    xtwx = (X.T * w) @ X; covariance = np.linalg.pinv(xtwx) * sigma2; se = np.sqrt(np.maximum(np.diag(covariance), 0.0)); tvalues = np.divide(beta, se, out=np.zeros_like(beta), where=se > 0); pvalues = (2 * student_t.sf(np.abs(tvalues), df)).tolist()
    ybar = float(np.average(yv, weights=w)); r2 = 1.0 - float(np.sum(w * residual * residual) / np.sum(w * (yv - ybar) ** 2))
    coefficient_rows = [{"outcome": outcome, "term": term, "estimate": float(estimate), "std_error": float(error), "t_value": float(tv), "p_value": float(p), "n_cells": len(rows), "residual_df": df} for term, estimate, error, tv, p in zip(names, beta, se, tvalues, pvalues)]
    return coefficient_rows, {"outcome": outcome, "n_cells": len(rows), "r2_weighted": r2, "baseline_creation": baseline["creation"], "baseline_maintenance": baseline["maintenance"], "baseline_language": baseline["language"], "eligible_languages": languages}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E6-r01-integration")
    ap.add_argument("--join", type=Path, default=None)
    ap.add_argument("--out-root", type=Path, default=None)
    ap.add_argument("--batch-rows", type=int, default=10000)
    args = ap.parse_args()
    root = args.out_root or Path("outputs") / "runs"
    join = args.join or Path("outputs") / "runs" / args.run_id / "step2_join_audit" / "e6_representative_join.parquet"
    j = str(join).replace("\\", "/"); con = duckdb.connect(); con.execute("SET threads=4")
    e3 = str(Path("outputs/runs/E3-r01-primary/structural_features.parquet")).replace("\\", "/")
    e4 = str(Path("outputs/runs/E4-r01-primary/phrasing_features.parquet")).replace("\\", "/")
    common = f"j.cohort, {cls_expr('creation_agent_explicit')} AS creation_class, {cls_expr('maintenance_agent_explicit')} AS maintenance_class, COALESCE(j.body_language, 'unknown') AS language_class"
    controls = "AVG(CAST(j.catalog_flag AS DOUBLE)) AS catalog_share, AVG(CAST(j.template_flag AS DOUBLE)) AS template_share, AVG(CAST(j.bulk_repo_flag AS DOUBLE)) AS bulk_share, AVG(CASE WHEN j.location_class = 'canonical' THEN 1.0 ELSE 0.0 END) AS canonical_share, AVG(CASE WHEN j.location_class = 'skills-dir' THEN 1.0 ELSE 0.0 END) AS skills_dir_share, AVG(CASE WHEN j.location_class NOT IN ('canonical', 'skills-dir') THEN 1.0 ELSE 0.0 END) AS other_location_share, AVG(LOG(1 + COALESCE(j.repo_rank, 0))) AS mean_log_repo_rank"
    e3_query = f"SELECT {common}, COUNT(*)::BIGINT AS n, AVG(s.body_words) AS e3_mean_body_words, AVG(s.n_headings) AS e3_mean_headings, {controls} FROM read_parquet('{j}') j JOIN read_parquet('{e3}') s USING (file_sha) WHERE j.cohort IS NOT NULL AND j.cohort <> 'other_or_undated' GROUP BY ALL"
    e4_query = f"SELECT {common}, COUNT(*)::BIGINT AS e4_n, AVG(p.body_ttr) AS e4_mean_body_ttr, AVG(p.body_token_count) AS e4_mean_body_tokens, {controls} FROM read_parquet('{j}') j JOIN read_parquet('{e4}') p USING (file_sha) WHERE j.cohort IS NOT NULL AND j.cohort <> 'other_or_undated' GROUP BY ALL"
    combined: dict[tuple[str, str, str, str], dict[str, object]] = {}
    for row in con.execute(e3_query).fetchall():
        key = tuple(str(x) for x in row[:4]); combined[key] = {"cohort": key[0], "creation_class": key[1], "maintenance_class": key[2], "language_class": key[3], "n": int(row[4]), "e3_mean_body_words": row[5], "e3_mean_headings": row[6], "catalog_share": row[7], "template_share": row[8], "bulk_share": row[9], "canonical_share": row[10], "skills_dir_share": row[11], "other_location_share": row[12], "mean_log_repo_rank": row[13]}
    for row in con.execute(e4_query).fetchall():
        key = tuple(str(x) for x in row[:4]); combined.setdefault(key, {"cohort": key[0], "creation_class": key[1], "maintenance_class": key[2], "language_class": key[3], "n": int(row[4])}); combined[key].update({"e4_n": int(row[4]), "e4_mean_body_ttr": row[5], "e4_mean_body_tokens": row[6], "catalog_share": row[7], "template_share": row[8], "bulk_share": row[9], "canonical_share": row[10], "skills_dir_share": row[11], "other_location_share": row[12], "mean_log_repo_rank": row[13]})
    centers = np.load(Path("outputs/runs/E5-r01-primary/step5_clusters/primary_k64_seed17_centers.npz"))["centers"].astype(np.float32)
    e5 = str(Path("outputs/runs/E5-r01-primary/embeddings_body_prose.parquet")).replace("\\", "/")
    control_query = f"SELECT {common}, {controls} FROM read_parquet('{j}') j WHERE j.cohort IS NOT NULL AND j.cohort <> 'other_or_undated' GROUP BY ALL"
    control_values = {}
    for row in con.execute(control_query).fetchall():
        key = tuple(str(x) for x in row[:4])
        control_values[key] = {"catalog_share": row[4], "template_share": row[5], "bulk_share": row[6], "canonical_share": row[7], "skills_dir_share": row[8], "other_location_share": row[9], "mean_log_repo_rank": row[10]}
    cluster_counts: dict[tuple[str, str, str, str, int], int] = defaultdict(int); e5_denoms: dict[tuple[str, str, str, str], int] = defaultdict(int)
    reader = con.sql(f"SELECT {common}, e.embedding FROM read_parquet('{j}') j JOIN read_parquet('{e5}') e USING (file_sha) WHERE j.cohort IS NOT NULL AND j.cohort <> 'other_or_undated' AND e.embedding IS NOT NULL").fetch_record_batch(rows_per_batch=args.batch_rows)
    for batch in reader:
        data = batch.to_pydict(); labels = np.argmax(np.asarray(data["embedding"], dtype=np.float32) @ centers.T, axis=1)
        for i, label in enumerate(labels.tolist()):
            key = tuple(str(data[field][i]) for field in ("cohort", "creation_class", "maintenance_class", "language_class")); cluster_counts[(*key, int(label))] += 1; e5_denoms[key] += 1
    for key, denominator in e5_denoms.items():
        values = np.asarray([cluster_counts.get((*key, cluster), 0) for cluster in range(64)], dtype=np.float64); shares = values[values > 0] / denominator; entropy = float(-np.sum(shares * np.log(shares))); row = combined.setdefault(key, {"cohort": key[0], "creation_class": key[1], "maintenance_class": key[2], "language_class": key[3], "n": denominator}); row.update(control_values.get(key, {})); row.update({"e5_n": denominator, "e5_normalized_entropy": entropy / math.log(64), "e5_effective_cluster_count": math.exp(entropy)})
    con.close()
    rows = list(combined.values()); cohort_order = {value: index for index, value in enumerate(["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"])}
    for row in rows: row["cohort_index"] = cohort_order[row["cohort"]]
    eligible_counts = defaultdict(int)
    for row in rows:
        if row["n"] >= 30: eligible_counts[row["language_class"]] += 1
    eligible_languages = {language for language, count in eligible_counts.items() if count >= 6}
    eligible = [row for row in rows if row["n"] >= 30 and row["language_class"] in eligible_languages]
    out = root / "E3-r04-e6-joint"; out.mkdir(parents=True, exist_ok=True)
    e4out = root / "E4-r04-e6-joint"; e4out.mkdir(parents=True, exist_ok=True)
    e5out = root / "E5-r04-e6-joint"; e5out.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), out / "joint_authorship_language_summary.parquet", compression="zstd")
    for output_dir in (out, e4out, e5out):
        pq.write_table(pa.Table.from_pylist(rows), output_dir / "joint_authorship_language_summary.parquet", compression="zstd")
    coefficient_rows: list[dict[str, object]] = []; model_summaries: list[dict[str, object]] = []
    for outcome, run_dir in (("e3_mean_body_words", out), ("e4_mean_body_ttr", e4out), ("e5_normalized_entropy", e5out)):
        model_rows = [row for row in eligible if row.get(outcome) is not None]
        if len(model_rows) < 10: continue
        coefficients, model_summary = fit_wls(model_rows, outcome); coefficient_rows.extend(coefficients); model_summaries.append(model_summary)
    if coefficient_rows:
        adjusted = bh_adjust([row["p_value"] for row in coefficient_rows]);
        for row, value in zip(coefficient_rows, adjusted): row["fdr_p_value"] = value
    for output_dir in (out, e4out, e5out):
        pq.write_table(pa.Table.from_pylist(coefficient_rows), output_dir / "cohort_model_coefficients.parquet", compression="zstd")
        (output_dir / "complete.json").write_text(json.dumps({"run_id": output_dir.name, "status": "complete", "step": 5}) + "\n", encoding="utf-8")
        (output_dir / "summary.json").write_text(json.dumps({"run_id": output_dir.name, "status": "complete", "eligible_rows": len(eligible), "eligible_languages": sorted(eligible_languages), "small_cell_rows_excluded": len(rows) - len(eligible), "models": model_summaries}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "runs": ["E3-r04-e6-joint", "E4-r04-e6-joint", "E5-r04-e6-joint"], "joint_rows": len(rows), "eligible_rows": len(eligible), "eligible_languages": sorted(eligible_languages), "models": model_summaries}, indent=2))


if __name__ == "__main__":
    main()
