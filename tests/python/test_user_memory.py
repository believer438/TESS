from core.memory.service import UserMemoryService


async def test_user_memory_is_explicit_scoped_and_restart_safe(tmp_path):
    path = tmp_path / "memory.json"
    service = UserMemoryService(path=path)
    saved = await service.set("user-1", "preferred_language", "fr")
    assert saved.value == "fr"
    assert [item.key for item in await service.list_for_user("user-2")] == []

    restored = UserMemoryService(path=path)
    items = await restored.list_for_user("user-1")
    assert len(items) == 1 and items[0].value == "fr"
    assert await restored.delete("user-1", "preferred_language") is True
    assert await restored.list_for_user("user-1") == []


async def test_user_memory_rejects_non_explicit_keys(tmp_path):
    service = UserMemoryService(path=tmp_path / "memory.json")
    try:
        await service.set("user-1", "conversation_dump", "secret")
    except PermissionError:
        pass
    else:
        raise AssertionError("La mémoire ne doit pas accepter une clé non autorisée")
