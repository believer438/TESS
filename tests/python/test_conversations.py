from __future__ import annotations

import pytest

from core.conversations.service import ConversationService
from core.api.services.orchestrator import OrchestratorService
from core.conversations.service import _summary_excerpt, _summary_turns


def test_summary_selects_relevant_middle_turns_in_original_order() -> None:
    turns = [
        {"role": "user", "content": "Bonjour"},
        {"role": "assistant", "content": "Comment aider ?"},
        {"role": "user", "content": "Le laboratoire de chimie déménage."},
        {"role": "assistant", "content": "Le laboratoire de chimie ouvre lundi."},
        {"role": "user", "content": "Parlons maintenant de transport."},
        {"role": "assistant", "content": "Le bus arrive demain."},
    ]

    selected = _summary_turns(turns, "Rappelle le laboratoire de chimie")

    assert [index for index, _ in selected] == [3, 4]


def test_summary_without_query_keeps_opening_turns() -> None:
    turns = [{"role": "user", "content": f"Tour {index}"} for index in range(8)]

    assert [index for index, _ in _summary_turns(turns, "")] == [1, 2, 3, 4]


def test_summary_excerpt_keeps_a_match_late_in_a_long_turn() -> None:
    content = "texte ordinaire " * 80 + "Le laboratoire ouvre lundi."

    excerpt = _summary_excerpt(content, "laboratoire", 100)

    assert len(excerpt) <= 100
    assert "laboratoire" in excerpt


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


def test_context_keeps_recent_turns_for_natural_follow_up() -> None:
    history = [
        {"role": "user", "content": "Je cherche ma commande."},
        {"role": "assistant", "content": "Quel est son numéro ?"},
        {"role": "user", "content": "Je ne l'ai pas."},
    ]

    selected, summary = OrchestratorService._select_conversation_context(
        history,
        "Historique ancien",
        "et le numero ?",
    )

    assert selected == history[-2:]
    assert summary == ""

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
async def test_conversation_context_keeps_recent_turns_and_summarizes_older_turns(tmp_path) -> None:
    service = ConversationService(path=tmp_path / "conversations.json")
    for index in range(20):
        await service.append_turn(
            user_id="guest_guest-session",
            session_id="guest-session",
            role="user" if index % 2 == 0 else "assistant",
            content=f"Tour {index}: faculté, professeurs et sujet important.",
        )

    recent, summary = await service.context_for_user(
        "guest_guest-session",
        "guest-session",
        recent_turns=6,
        summary_chars=1000,
    )
    assert len(recent) == 6
    assert recent[0]["content"].startswith("Tour 14")
    assert "Historique antérieur" in summary
    assert "Tour 0" in summary


@pytest.mark.asyncio
async def test_chat_context_does_not_load_old_turns_without_history_reference(tmp_path) -> None:
    service = ConversationService(path=tmp_path / "conversations.json")
    for index in range(20):
        await service.append_turn(
            user_id="guest_guest-session",
            session_id="guest-session",
            role="user" if index % 2 == 0 else "assistant",
            content=f"Tour {index}: faculté, professeurs et sujet important.",
        )

    recent, summary = await service.context_for_user(
        "guest_guest-session",
        "guest-session",
        query="bonjour",
    )
    assert len(recent) == 6
    assert summary == ""

    recalled, recalled_summary = await service.context_for_user(
        "guest_guest-session",
        "guest-session",
        query="rappelle-moi notre conversation sur la faculté",
    )
    assert len(recalled) == 6
    assert "Historique récupéré à la demande" in recalled_summary
    assert "faculté" in recalled_summary


@pytest.mark.asyncio
async def test_guest_conversation_can_be_claimed_by_authenticated_account(tmp_path) -> None:
    service = ConversationService(path=tmp_path / "conversations.json")
    await service.append_turn(
        user_id="guest_guest-session",
        session_id="guest-session",
        role="user",
        content="Je parle de ma faculté.",
    )

    assert await service.claim_session(
        "guest_guest-session", "account-1", "guest-session"
    ) is True
    messages = await service.messages_for_user("account-1", "guest-session")
    assert messages is not None
    assert messages[0].content == "Je parle de ma faculté."
    with pytest.raises(PermissionError):
        await service.messages_for_user("guest_guest-session", "guest-session")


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
