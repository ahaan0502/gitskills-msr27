import numpy as np
import pytest

from gitskills.semantic import (
    EMBEDDING_DIMENSION,
    MODEL_ID,
    MODEL_REVISION,
    chunk_text,
    embed_document,
    l2_normalize,
)


def test_model_pin_and_dimension() -> None:
    assert MODEL_ID == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert len(MODEL_REVISION) == 40
    assert EMBEDDING_DIMENSION == 384


def test_chunking_is_deterministic_and_overlapping() -> None:
    text = " ".join(f"w{i}" for i in range(300))
    chunks = chunk_text(text, max_words=10, overlap_words=2)
    assert chunks[0].split()[-2:] == chunks[1].split()[:2]
    assert chunk_text(text, max_words=10, overlap_words=2) == chunks


def test_chunking_empty_and_invalid_parameters() -> None:
    assert chunk_text(None) == []
    with pytest.raises(ValueError):
        chunk_text("text", max_words=2, overlap_words=2)


def test_normalization_rejects_zero_and_nonfinite() -> None:
    vector = l2_normalize(np.array([3.0, 4.0]))
    assert np.isclose(np.linalg.norm(vector), 1.0)
    with pytest.raises(ValueError):
        l2_normalize(np.zeros(3))
    with pytest.raises(ValueError):
        l2_normalize(np.array([np.nan, 1.0]))


class FakeModel:
    def encode(self, texts, **kwargs):
        return np.ones((len(texts), EMBEDDING_DIMENSION), dtype=np.float32)


def test_document_embedding_shape_and_norm() -> None:
    vector = embed_document(FakeModel(), "one two three")
    assert vector is not None
    assert vector.shape == (EMBEDDING_DIMENSION,)
    assert np.isclose(np.linalg.norm(vector), 1.0)
    assert embed_document(FakeModel(), "") is None
