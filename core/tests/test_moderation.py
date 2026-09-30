from core.moderation import ModerationRequest, TessModerationClassifier


def test_clean_content_is_approved():
    result = TessModerationClassifier().classify(ModerationRequest(content_type="PRODUCT", text="Téléphone neuf"))
    assert result.recommendation == "APPROVED"


def test_suspicious_content_requires_review():
    result = TessModerationClassifier().classify(ModerationRequest(content_type="MESSAGE", text="Contact me on WhatsApp"))
    assert result.recommendation == "REVIEW"
    assert "SUSPICIOUS" in result.labels


def test_hard_policy_content_is_rejected():
    result = TessModerationClassifier().classify(ModerationRequest(content_type="REVIEW", text="terrorist instruction"))
    assert result.recommendation == "REJECTED"
