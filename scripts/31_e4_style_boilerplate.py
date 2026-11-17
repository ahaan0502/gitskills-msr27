#!/usr/bin/env python3
"""E4-r01 Step 6: aggregate style, boilerplate, and description/body agreement."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pandas as pd

from gitskills.config import OUT_DIR
from gitskills.phrasing import tokenize


COHORTS = ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"]
VIEWS = ("description", "body_prose", "combined")
ENGLISH = {"en", "eng", "english"}
SECOND_PERSON = re.compile(r"\b(?:you|your|yours|yourself|yourselves)\b", re.I)
IMPERATIVE_START = re.compile(
    r"(?:^|[.!?]\s+)(?:please\s+)?(?:add|allow|answer|apply|build|call|check|choose|clean|click|close|compare|configure|connect|copy|create|delete|describe|display|edit|enable|enter|ensure|explain|export|find|follow|format|generate|get|install|keep|list|make|open|pass|plug|provide|read|remove|replace|report|reset|return|run|save|search|select|set|share|specify|start|stop|test|use|verify|write)\b",
    re.I,
)


def norm_hash(value: object) -> str | None:
    tokens = tokenize(value if isinstance(value, str) else "")
    if not tokens:
        return None
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()


def style_flags(value: object) -> tuple[bool, bool]:
    text = value if isinstance(value, str) else ""
    return bool(IMPERATIVE_START.search(text)), bool(SECOND_PERSON.search(text))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E4-r01-primary")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--shards", type=int, default=16)
    ap.add_argument("--min-boilerplate-df", type=int, default=50)
    args = ap.parse_args()
    out = args.out_dir or OUT_DIR / "runs" / args.run_id / "step6_style_boilerplate"
    out.mkdir(parents=True, exist_ok=True)
    input_root = OUT_DIR / "runs" / args.run_id / "phrasing_input_shards"
    progress_path = out / "progress.json"
    complete_path = out / "complete.json"
    if complete_path.exists():
        raise SystemExit("Step 6 output already exists; remove it only after confirming a restart is intended")

    # Aggregate only: no source text, phrase strings, or repository identifiers leave this process.
    totals: Counter[tuple[str, str, str]] = Counter()
    style_counts: Counter[tuple[str, str, str, str]] = Counter()
    duplicate_counts: Counter[tuple[str, str, str]] = Counter()
    duplicate_docs: Counter[tuple[str, str, str]] = Counter()
    seen_hashes: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    processed = 0
    started = time.time()

    for shard in range(args.shards):
        shard_glob = str(input_root / f"shard={shard}" / "*.parquet").replace("\\", "/")
        con = duckdb.connect()
        con.execute("SET threads=1")
        con.execute("SET preserve_insertion_order=false")
        con.execute(f"SELECT fm_description, body_prose, cohort, description_language, body_language, description_status, body_status FROM read_parquet('{shard_glob}')")
        while True:
            rows = con.fetchmany(1000)
            if not rows:
                break
            for description, body, cohort, desc_lang, body_lang, desc_status, body_status in rows:
                processed += 1
                if cohort not in COHORTS:
                    continue
                values = {
                    "description": (description, desc_lang, desc_status),
                    "body_prose": (body, body_lang, body_status),
                    "combined": ((description or "") + "\n" + (body or ""), None, "combined"),
                }
                for view, (text_value, language, status) in values.items():
                    key = (cohort, view, "all")
                    totals[key] += 1
                    h = norm_hash(text_value)
                    if h is not None:
                        seen_hashes[key].add(h)
                    if view == "combined":
                        eligible = desc_lang in ENGLISH and body_lang in ENGLISH
                    else:
                        eligible = language in ENGLISH
                    if eligible and status not in {"excluded_parse_error", "excluded_structural"}:
                        imperative, second = style_flags(text_value)
                        style_counts[(cohort, view, "english_eligible", "eligible")] += 1
                        style_counts[(cohort, view, "imperative", "positive" if imperative else "negative")] += 1
                        style_counts[(cohort, view, "second_person", "positive" if second else "negative")] += 1
                    else:
                        style_counts[(cohort, view, "style_classification", "unknown_or_unsupported")] += 1
            progress_path.write_text(json.dumps({"run_id": args.run_id, "status": "running", "rows_processed": processed, "shard": shard, "updated_epoch": time.time()}, indent=2) + "\n", encoding="utf-8")
        con.close()

    for key, hashes in seen_hashes.items():
        total = totals[key]
        duplicate_counts[key] = total - len(hashes)
        # This remains a document-level exact-repeat signal, not a claim about near-duplicate prose.
        duplicate_docs[key] = duplicate_counts[key]

    rows = []
    for (cohort, view, feature, outcome), count in sorted(style_counts.items()):
        rows.append({"cohort": cohort, "view": view, "feature": feature, "outcome": outcome, "count": count})
    pd.DataFrame(rows).to_csv(out / "style_summary.csv", index=False)
    dup_rows = [{"cohort": c, "view": v, "metric": "exact_normalized_duplicate_rows", "count": duplicate_counts[(c, v, "all")], "denominator": totals[(c, v, "all")]} for c in COHORTS for v in VIEWS]
    pd.DataFrame(dup_rows).to_csv(out / "exact_duplicate_summary.csv", index=False)

    # Step 5's exact candidate table is already frequency-thresholded. Summarize it without copying strings.
    ngram_path = OUT_DIR / "runs" / args.run_id / "step5_cohort_ngrams" / "ngram_trends.csv"
    if ngram_path.exists():
        ngrams = pd.read_csv(ngram_path)
        ngrams = ngrams[ngrams["early_document_frequency"].ge(args.min_boilerplate_df) | ngrams["late_document_frequency"].ge(args.min_boilerplate_df)]
        boiler = (ngrams.groupby(["view", "n", "early_cohort", "late_cohort"], as_index=False)
                  .agg(supported_phrase_count=("ngram", "count"),
                       early_total_document_frequency=("early_document_frequency", "sum"),
                       late_total_document_frequency=("late_document_frequency", "sum"),
                       early_max_document_frequency=("early_document_frequency", "max"),
                       late_max_document_frequency=("late_document_frequency", "max")))
        boiler.to_csv(out / "boilerplate_summary.csv", index=False)
    else:
        pd.DataFrame(columns=["view", "n", "early_cohort", "late_cohort", "supported_phrase_count", "early_total_document_frequency", "late_total_document_frequency", "early_max_document_frequency", "late_max_document_frequency"]).to_csv(out / "boilerplate_summary.csv", index=False)

    summary = {"run_id": args.run_id, "status": "complete", "rows_processed": processed, "cohorts": COHORTS, "english_style_rules": "imperative sentence-start cue list and second-person pronoun list", "unsupported_language_policy": "unknown_or_unsupported", "boilerplate_threshold_document_frequency": args.min_boilerplate_df, "elapsed_seconds": round(time.time() - started, 2)}
    progress_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    complete_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
