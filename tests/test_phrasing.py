from gitskills.phrasing import PHRASING_VERSION, normalize_text, text_stats, tokenize


def test_normalization_is_versioned_and_casefolded():
    assert PHRASING_VERSION == "e4-phrasing-v1"
    assert normalize_text("Café  TEST") == "café test"


def test_masks_urls_code_and_numbers():
    tokens = tokenize("See https://example.test/x and `Run 123` in 2024.")
    assert tokens == ["see", "<URL>", "and", "<CODE>", "in", "<NUM>"]


def test_apostrophes_and_unicode_words_are_preserved():
    assert tokenize("Don't use naïve méthode") == ["don't", "use", "naïve", "méthode"]


def test_empty_stats_are_explicit():
    assert tokenize(None) == []
    assert text_stats([]) == (0, 0, None)
    assert text_stats(["a", "a", "b"]) == (3, 2, 2 / 3)
