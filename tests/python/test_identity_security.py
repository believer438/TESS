import pytest
from pydantic import ValidationError

from core.api.schemas import ChatRequest
from core.identity.schemas import LoginRequest, RegisterRequest
from core.identity.security import hash_password, verify_password


def test_bcrypt_password_round_trip_without_passlib_backend_probe() -> None:
    password = "TESS-Test-123!"
    hashed = hash_password(password)

    assert hashed.startswith("$2")
    assert verify_password(password, hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_chat_request_accepts_legacy_text_payload() -> None:
    assert ChatRequest.model_validate({"message": "salut"}).message == "salut"
    assert ChatRequest.model_validate({"text": "salut"}).message == "salut"


def test_identity_rejects_passwords_that_bcrypt_cannot_store() -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="person@example.com", password="é" * 80)
    with pytest.raises(ValidationError):
        LoginRequest(email="person@example.com", password="x" * 73)
