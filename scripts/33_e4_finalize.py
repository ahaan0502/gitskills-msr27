#!/usr/bin/env python3
"""E4-r01 Step 8: validate prior outputs and write an aggregate synthesis record."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from gitskills.config import OUT_DIR


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    root = OUT_DIR / "runs" / args.run_id
    out = args.out_dir or root / "step8_synthesis"
    out.mkdir(parents=True, exist_ok=True)

    required = [
        root / "phrasing_features.complete.json",
        root / "step5_cohort_ngrams" / "summary.json",
        root / "step6_style_boilerplate" / "complete.json",
        root / "step7_sensitivities" / "summary.json",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise SystemExit("Missing required completion markers: " + ", ".join(missing))

    ngrams = pd.read_csv(root / "step5_cohort_ngrams" / "ngram_trends.csv")
    directions = ngrams["direction"].value_counts().to_dict()
    sensitivity = pd.read_csv(root / "step7_sensitivities" / "sensitivity_overall.csv")
    agreement = pd.read_csv(root / "step7_sensitivities" / "language_agreement.csv")
    summary = {
        "run_id": args.run_id,
        "status": "complete",
        "steps_complete": list(range(1, 9)),
        "primary_population": int(sensitivity.loc[sensitivity.sensitivity == "distinct_primary", "n_units"].iloc[0]),
        "copy_inclusive_population": int(sensitivity.loc[sensitivity.sensitivity == "copy_inclusive_occurrences", "n_units"].iloc[0]),
        "ngram_trend_rows": int(len(ngrams)),
        "ngram_direction_counts": {str(k): int(v) for k, v in directions.items()},
        "language_agreement_rates": {str(row.sensitivity): float(row.agreement_rate) for row in agreement.itertuples()},
        "interpretation": "mixed_descriptive_evidence; no causal or authorship claim",
        "limitations": [
            "dated cohorts are E0-valid and July 2026 is partial",
            "style rules are English-only cue heuristics, not syntactic parses",
            "n-gram outputs are frequency-thresholded and raw strings remain ignored",
            "exact normalized duplicates are narrower than near-duplicate boilerplate",
            "copy-inclusive and repository-sensitive populations change denominators",
            "phrasing similarity does not establish common authorship or semantic equivalence",
        ],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
