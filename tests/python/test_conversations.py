from __future__ import annotations

import pytest

from core.conversations.service import ConversationService


class _MemoryConversationStore:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def append_turn(self, **kwargs):
        self.calls.append(("append", kwargs))
        from datetime import UTC, datetime
        from core.conversations.service import ConversationSummary
        now = datetime.now(UTC)
        return ConversationSummary(id=kwargs["session_id"], title=kwargs.get("title") or "stored", created_at=now, updated_at=now)

    async def list_for_user(self, user_id, search):
        self.calls.append(("list", {"user_id": user_id, "search": search}))
        return []

    async def messages_for_user(self, user_id, session_id):
        self.calls.append(("messages", {"user_id": user_id, "session_id": session_id}))
        return []

    async def delete(self, user_id, session_id):
        self.calls.append(("delete", {"user_id": user_id, "session_id": session_id}))
        return True


@pytest.mark.asyncio
async def test_conversation_service_persists_turns_and_searches_by_user(tmp_path) -> None:
    path = tmp_path / "conversations.json"
    service = ConversationService(path=path)

    await service.append_turn(
        user_id="user-1",
        session_id="sess-1",
        role="user",
        content="Analyse la circulation de Goma",
        title="Analyse circulation",
    )
    await service.append_turn(
        user_id="user-1",
        session_id="sess-1",
        role="assistant",
        content="La réponse opérationnelle est en préparation.",
    )

    reloaded = ConversationService(path=path)
    items = await reloaded.list_for_user("user-1", search="circulation")
    assert [item.id for item in items] == ["sess-1"]
    messages = await reloaded.messages_for_user("user-1", "sess-1")
    assert messages is not None
    assert [item.role for item in messages] == ["user", "assistant"]


@pytest.mark.asyncio
async def test_conversation_service_isolates_users_and_prevents_session_takeover(tmp_path) -> None:
    service = ConversationService(path=tmp_path / "conversations.json")
    await service.append_turn(
        user_id="user-1", session_id="sess-private", role="user", content="secret"
    )

    assert await service.list_for_user("user-2") == []
    with pytest.raises(PermissionError):
        await service.messages_for_user("user-2", "sess-private")
    with pytest.raises(PermissionError):
        await service.append_turn(
            user_id="user-2", session_id="sess-private", role="user", content="takeover"
        )
    with pytest.raises(PermissionError):
        await service.delete("user-2", "sess-private")


@pytest.mark.asyncio
async def test_uuid_users_delegate_conversation_operations_to_durable_store(tmp_path) -> None:
    store = _MemoryConversationStore()
    service = ConversationService(path=tmp_path / "unused.json", store=store)
    user_id = "00000000-0000-0000-0000-000000000001"

    await service.append_turn(user_id=user_id, session_id="sess-db", role="user", content="hello", title="Titre")
    await service.list_for_user(user_id, search="hello")
    await service.messages_for_user(user_id, "sess-db")
    assert await service.delete(user_id, "sess-db") is True

    assert [name for name, _ in store.calls] == ["append", "list", "messages", "delete"]
    assert store.calls[0][1]["title"] == "Titre"
