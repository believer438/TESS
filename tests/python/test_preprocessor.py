from core.intelligence.preprocessor import preprocess_text


def test_preprocessor_classifies_short_french_text_without_llm() -> None:
    profile = preprocess_text("bonjour")
    assert profile.input_type == "text"
    assert profile.language == "fr"
    assert profile.complexity == "low"
    assert profile.estimated_tokens == 2


def test_preprocessor_prioritizes_sensitive_long_input() -> None:
    profile = preprocess_text("Il y a un danger avec un couteau. " + ("fait " * 400))
    assert profile.complexity == "high"
    assert profile.priority == "high"
