#!/usr/bin/env python3
"""Build compact, anonymized JSON snapshots for the D3 GitHub Pages site."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import duckdb


ROOT = Path("outputs")
OUT = Path("docs/visualizations/data")


def csv_rows(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def numeric(rows: list[dict[str, object]], fields: tuple[str, ...]) -> list[dict[str, object]]:
    out = []
    for row in rows:
        item = {}
        for key, value in row.items():
            if key in fields:
                try: item[key] = float(value) if "." in value else int(value)
                except (ValueError, TypeError): item[key] = value
            elif key in ("cohort", "stratum", "left_cohort", "right_cohort", "location_class", "dimension", "unit", "language", "metric", "sensitivity", "population", "growth_category", "bound", "signal", "experiment", "outcome", "direction", "term_family"):
                item[key] = value
        out.append(item)
    return out


def parquet_rows(path: Path, query: str) -> list[dict[str, object]]:
    con = duckdb.connect()
    result = con.execute(query.format(path=path.as_posix())).fetchdf().to_dict("records")
    con.close()
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data: dict[str, object] = {}
    data["e0"] = {
        "monthly_cohorts": numeric(csv_rows(ROOT / "date_audit_full/monthly_cohorts.csv"), ("distinct_contents", "repos")),
        "coverage_by_location": numeric(csv_rows(ROOT / "date_audit_full/coverage_by_location.csv"), ("distinct_contents", "with_history", "pct_with_history")),
        "born_with_repo": numeric(csv_rows(ROOT / "date_audit_full/born_with_repo.csv"), ("n_dated", "pct_first_commit_within_1d_of_repo_creation")),
    }
    data["e1"] = {
        "overall_language": numeric(csv_rows(ROOT / "e1_overall_language_shares.csv"), ("n_observations", "n_distinct_skills", "denominator", "share")),
        "cohort_language": numeric(csv_rows(ROOT / "e1_cohort_language_shares.csv"), ("n_observations", "n_distinct_skills", "denominator", "unknown_observations", "share", "unknown_share")),
        "agreement": numeric(csv_rows(ROOT / "e1_description_body_agreement.csv"), ("n_units", "both_detected", "agreed", "agreement_rate", "rate")),
    }
    e2_cohort_shares = numeric(csv_rows(ROOT / "e2_step6_summary.csv"), ("n_total", "n_history", "n_unknown_history", "creation_positive", "maintenance_positive", "creation_share_history", "creation_share_all", "maintenance_share_history", "maintenance_share_all", "maintenance_any_share_history", "maintenance_any_share_all"))
    for row in e2_cohort_shares:
        if row.get("dimension") == "cohort":
            row["cohort"] = row.pop("stratum", None)
    data["e2"] = {
        "cohort_shares": e2_cohort_shares,
        "final_range": numeric(csv_rows(ROOT / "e2_step8_final_range.csv"), ("n", "denominator_history", "share_history")),
    }
    data["e3"] = {
        "cohort_summary": numeric(csv_rows(ROOT / "runs/E3-r01-primary/step5_cohort_structure/cohort_size_and_template_summary.csv"), ("n_skills", "body_chars_mean", "body_chars_median", "body_words_mean", "body_words_median", "headings_mean", "headings_median", "paragraphs_mean", "paragraphs_median", "n_unique_templates", "template_entropy_bits", "top_template_share")),
        "feature_prevalence": numeric(csv_rows(ROOT / "runs/E3-r01-primary/step5_cohort_structure/cohort_feature_prevalence.csv"), ("n", "n_skills", "share", "wilson95_low", "wilson95_high")),
        "concentration": numeric(csv_rows(ROOT / "runs/E3-r01-primary/step7_concentration_similarity/cohort_concentration.csv"), ("n_skills", "n_unique_templates", "template_entropy_bits", "effective_template_count", "top_template_share")),
        "pairwise_similarity": numeric(csv_rows(ROOT / "runs/E3-r01-primary/step7_concentration_similarity/equal_sample_pairwise_similarity.csv"), ("n_left", "n_right", "pair_count", "exact_template_match_rate", "feature_jaccard_mean", "feature_jaccard_median", "block_sequence_ratio_mean", "block_sequence_ratio_median")),
    }
    lexical = csv_rows(ROOT / "runs/E4-r01-primary/step5_cohort_ngrams/cohort_lexical_summary.csv")
    lexical_map = {}
    for row in lexical:
        prefix = {"body_prose": "body", "description": "description"}.get(row["view"])
        if prefix:
            item = lexical_map.setdefault(row["cohort"], {"cohort": row["cohort"]})
            item[f"{prefix}_tokens_median"] = float(row["token_count_median"])
            item[f"{prefix}_ttr_median"] = float(row["ttr_median"])
    style_map = {}
    for row in csv_rows(ROOT / "runs/E4-r01-primary/step6_style_boilerplate/style_summary.csv"):
        if row["view"] not in ("body_prose", "description"): continue
        item = style_map.setdefault(row["cohort"], {"cohort": row["cohort"]})
        prefix = "body" if row["view"] == "body_prose" else "description"
        if row["feature"] == "english_eligible": item[f"{prefix}_eligible"] = int(row["count"])
        if row["feature"] in ("imperative", "second_person") and row["outcome"] == "positive": item[f"{prefix}_{row['feature']}_positive"] = int(row["count"])
    for item in style_map.values():
        for prefix in ("body", "description"):
            eligible = item.get(f"{prefix}_eligible", 0)
            item[f"{prefix}_imperative_share"] = item.get(f"{prefix}_imperative_positive", 0) / eligible if eligible else 0
            item[f"{prefix}_second_person_share"] = item.get(f"{prefix}_second_person_positive", 0) / eligible if eligible else 0
    data["e4"] = {
        "cohort_lexical": list(lexical_map.values()),
        "style": list(style_map.values()),
        "sensitivity": numeric(csv_rows(ROOT / "runs/E4-r01-primary/step7_sensitivities/sensitivity_cohort.csv"), ("n_units", "n_distinct_contents", "description_tokens_median", "body_tokens_median", "description_ttr_median", "body_ttr_median", "description_body_language_agreement")),
        "ngram_direction_counts": [{"direction": direction, "count": sum(1 for row in csv_rows(ROOT / "runs/E4-r01-primary/step5_cohort_ngrams/ngram_trends.csv") if row["direction"] == direction)} for direction in ("rising", "falling")],
    }
    data["e5"] = {
        "cohort_concentration": parquet_rows(ROOT / "runs/E5-r01-primary/step6_cohort_diversity/cohort_cluster_concentration.parquet", "SELECT cohort, normalized_entropy, effective_cluster_count, clusters_for_80pct FROM read_parquet('{path}') WHERE k=64 AND seed=17 ORDER BY cohort"),
        "pairwise_distance": parquet_rows(ROOT / "runs/E5-r01-primary/step6_cohort_diversity/pairwise_distance_summary.parquet", "SELECT relation, cohort_a, cohort_b, mean, median, q10, q90, pair_budget FROM read_parquet('{path}') ORDER BY cohort_a, cohort_b"),
        "topic_growth": parquet_rows(ROOT / "runs/E5-r01-primary/step7_topic_growth/topic_growth.parquet", "SELECT growth_category, COUNT(*) AS cluster_count FROM read_parquet('{path}') GROUP BY growth_category ORDER BY growth_category"),
    }
    data["e6"] = json.loads((ROOT / "runs/E6-r01-integration/step7_integration/summary.json").read_text(encoding="utf-8"))
    required = {
        "e0.monthly_cohorts": data["e0"]["monthly_cohorts"], "e1.overall_language": data["e1"]["overall_language"],
        "e2.overall": [r for r in data["e2"]["cohort_shares"] if r.get("dimension") == "overall"],
        "e2.cohort_labels": [r for r in data["e2"]["cohort_shares"] if r.get("dimension") == "cohort" and r.get("cohort")],
        "e3.cohort_summary": data["e3"]["cohort_summary"], "e4.cohort_lexical": data["e4"]["cohort_lexical"],
        "e5.cohort_concentration": data["e5"]["cohort_concentration"], "e6.experiments": data["e6"]["experiments"],
    }
    missing = [name for name, value in required.items() if not value]
    if missing: raise SystemExit("missing visualization inputs: " + ", ".join(missing))
    (OUT / "figures.json").write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {OUT / 'figures.json'}")


if __name__ == "__main__": main()
