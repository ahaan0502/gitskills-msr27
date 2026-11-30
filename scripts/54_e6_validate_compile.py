#!/usr/bin/env python3
"""E6 Step 8: validate child runs and compile an aggregate completion record."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb


RUNS = [
    "E3-r02-e6-authorship", "E3-r03-e6-language", "E3-r04-e6-joint",
    "E4-r02-e6-authorship", "E4-r03-e6-language", "E4-r04-e6-joint",
    "E5-r02-e6-authorship", "E5-r03-e6-language", "E5-r04-e6-joint",
]
ROOT = Path("outputs/runs/E6-r01-integration")


def main() -> None:
    checks: dict[str, object] = {}
    markers = {}
    for run_id in RUNS:
        marker = Path("outputs/runs") / run_id / "complete.json"
        if not marker.exists():
            raise SystemExit(f"missing completion marker: {marker}")
        markers[run_id] = json.loads(marker.read_text(encoding="utf-8"))
    checks["child_completion_markers"] = {"passed": len(markers) == 9, "count": len(markers), "runs": sorted(markers)}

    con = duckdb.connect(); join = ROOT / "step2_join_audit/e6_representative_join.parquet"
    join_count, join_distinct = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT file_sha) FROM read_parquet('{join.as_posix()}')").fetchone()
    checks["join_integrity"] = {"passed": join_count == join_distinct == 1877981, "rows": join_count, "distinct_file_sha": join_distinct}
    checks["required_integration_outputs"] = {}
    required = [ROOT / "step7_integration/complete.json", ROOT / "step7_integration/summary.json", ROOT / "step7_integration/joint_interaction_coefficients.parquet", ROOT / "step6_robustness/summary.json"]
    for path in required:
        checks["required_integration_outputs"][str(path)] = path.exists()
    checks["privacy_schema"] = {}
    forbidden = ("name", "email", "commit_message", "repo_name", "repository_name", "raw_text", "body_text", "description_text")
    for path in [join, ROOT / "step7_integration/joint_interaction_coefficients.parquet"]:
        columns = [row[0] for row in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()]
        checks["privacy_schema"][str(path)] = {"passed": not any(any(token in column.lower() for token in forbidden) for column in columns), "columns": columns}
    con.close()
    passed = checks["child_completion_markers"]["passed"] and checks["join_integrity"]["passed"] and all(checks["required_integration_outputs"].values()) and all(value["passed"] for value in checks["privacy_schema"].values())
    result = {"status": "complete" if passed else "failed", "step": 8, "checks": checks, "scope_note": "E5 copy-inclusive entropy remains a documented deferred sensitivity because embeddings are representative-keyed; all nine E6 child runs and aggregate integration outputs are complete."}
    out = ROOT / "step8_validation"; out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (out / "complete.json").write_text(json.dumps({"status": result["status"], "step": 8}) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
