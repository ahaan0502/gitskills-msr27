"""Versioned E5 embedding helpers with deterministic document chunking."""
from __future__ import annotations

from typing import Any

import numpy as np


EMBEDDING_VERSION = "e5-semantic-v1"
MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
EMBEDDING_DIMENSION = 384
CHUNK_WORDS = 256
CHUNK_OVERLAP_WORDS = 32
BOUNDED_WINDOW_WORDS = 128


def chunk_text(text: object, max_words: int = CHUNK_WORDS, overlap_words: int = CHUNK_OVERLAP_WORDS) -> list[str]:
    """Split text into deterministic overlapping whitespace-token windows."""
    if not isinstance(text, str) or not text.strip():
        return []
    if max_words < 1 or overlap_words < 0 or overlap_words >= max_words:
        raise ValueError("require max_words > overlap_words >= 0")
    words = text.split()
    step = max_words - overlap_words
    return [" ".join(words[start : start + max_words]) for start in range(0, len(words), step)]


def bounded_head_tail(text: object, window_words: int = BOUNDED_WINDOW_WORDS) -> list[str]:
    """Return deterministic beginning/end windows for a bounded-cost embedding."""
    if not isinstance(text, str) or not text.strip():
        return []
    if window_words < 1:
        raise ValueError("window_words must be positive")
    words = text.split()
    if len(words) <= window_words:
        return [" ".join(words)]
    head = " ".join(words[:window_words])
    tail = " ".join(words[-window_words:])
    return [head, tail]


def l2_normalize(vector: np.ndarray) -> np.ndarray:
    """Return a finite unit vector, rejecting zero or non-finite inputs."""
    vector = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm == 0.0:
        raise ValueError("embedding vector must have a finite non-zero norm")
    return vector / norm


def embed_document(model: Any, text: object, batch_size: int = 32) -> np.ndarray | None:
    """Embed one document by mean-pooling normalized chunk embeddings."""
    chunks = chunk_text(text)
    if not chunks:
        return None
    encoded = model.encode(chunks, batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)
    return l2_normalize(np.asarray(encoded, dtype=np.float32).mean(axis=0))


def load_model(device: str = "cpu") -> Any:
    """Load exactly the pinned model revision; no silent model substitution."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device=device, local_files_only=True)
