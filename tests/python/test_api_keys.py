from core.security.api_keys import authenticate_api_key, parse_api_key_records


def test_api_key_scopes_are_mapped_without_global_access() -> None:
    records = parse_api_key_records(["portal=secret-value|chat:write,tools:register"])
    assert records[0].key_id == "portal"
    user = authenticate_api_key("portal.secret-value", ["portal=secret-value|chat:write,tools:register"])
    assert user is not None
    assert user.user_id == "app:portal"
    assert user.permissions == ["chat:write", "tools:register"]


def test_api_key_invalid_or_malformed_is_rejected() -> None:
    assert authenticate_api_key("portal.wrong", ["portal=secret-value|chat:write"]) is None
    assert authenticate_api_key("malformed", ["portal=secret-value|chat:write"]) is None
