#!/usr/bin/env python3
"""E5-r01 Step 2: validate the pinned embedding infrastructure on fixtures."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import sentence_transformers
import sklearn
import torch

from gitskills.semantic import (
    EMBEDDING_DIMENSION,
    EMBEDDING_VERSION,
    MODEL_ID,
    MODEL_REVISION,
    embed_document,
    load_model,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", default="E5-r01-primary")
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out = args.out_dir or Path("outputs") / "runs" / args.run_id / "step2_embedding_infrastructure"
    out.mkdir(parents=True, exist_ok=True)
    model = load_model(device="cpu")
    fixtures = [
        "Use the tool to inspect the repository and report the result.",
        "Décrire une procédure reproductible avec des étapes précises.",
        "",
    ]
    vectors = [embed_document(model, text) for text in fixtures]
    nonempty = [vector for vector in vectors if vector is not None]
    if not nonempty or any(vector.shape != (EMBEDDING_DIMENSION,) for vector in nonempty):
        raise SystemExit("embedding dimension validation failed")
    norms = [float(np.linalg.norm(vector)) for vector in nonempty]
    if any(not np.isfinite(norm) or abs(norm - 1.0) > 1e-5 for norm in norms):
        raise SystemExit("embedding norm validation failed")
    metadata = {
        "run_id": args.run_id,
        "status": "complete",
        "embedding_version": EMBEDDING_VERSION,
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "device": str(model.device),
        "sentence_transformers_version": sentence_transformers.__version__,
        "scikit_learn_version": sklearn.__version__,
        "torch_version": torch.__version__,
        "chunk_words": 256,
        "chunk_overlap_words": 32,
        "pooling": "mean of normalized chunk embeddings, followed by L2 normalization",
        "fixture_count": len(fixtures),
        "nonempty_fixture_count": len(nonempty),
        "fixture_norms": norms,
        "corpus_processing_started": False,
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
