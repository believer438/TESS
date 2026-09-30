from core.context.engine import ContextEngine


def test_explicit_empty_permissions_are_not_replaced_by_defaults() -> None:
    context = ContextEngine().create_default(
        session_id="sess_security",
        user_id="user_security",
        permissions=[],
    )

    assert context.user.permissions == []
    assert context.permissions == []


def test_omitted_permissions_remain_empty_by_default() -> None:
    context = ContextEngine().create_default(
        session_id="sess_default",
        user_id="user_default",
    )

    assert context.user.permissions == []
    assert context.permissions == []
