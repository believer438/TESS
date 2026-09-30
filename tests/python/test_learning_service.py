import asyncio

from core.events.bus import AsyncEventBus, EventType
from core.learning.service import FeedbackEntry, FeedbackStatus, LearningService


def test_learning_requires_review_before_promotion_and_redacts_secrets() -> None:
    async def run() -> None:
        bus = AsyncEventBus()
        events = []
        bus.subscribe(EventType.LEARNING_KNOWLEDGE_PROMOTED, events.append)
        service = LearningService(bus)
        entry = await service.submit(
            FeedbackEntry(
                user_id="u1",
                prompt="Quel est mon token sk-test-1234567890 ?",
                answer="Réponse incorrecte",
                correction="Ne jamais exposer ce token; la bonne réponse est prudente.",
                rating=1,
                domain="security",
            )
        )
        assert entry.status == FeedbackStatus.PENDING
        assert "sk-test" not in entry.prompt
        assert await service.list_knowledge() == []

        result = await service.review(
            entry.feedback_id,
            reviewer_id="operator-1",
            approve=True,
            reason="Correction validée",
        )
        assert result is not None
        reviewed, promoted = result
        assert reviewed.status == FeedbackStatus.APPROVED
        assert promoted is not None
        assert len(events) == 1

    asyncio.run(run())


def test_rejected_feedback_is_not_promoted() -> None:
    async def run() -> None:
        service = LearningService()
        entry = await service.submit(
            FeedbackEntry(
                user_id="u1",
                prompt="x",
                answer="y",
                correction="z",
            )
        )
        result = await service.review(
            entry.feedback_id,
            reviewer_id="operator-1",
            approve=False,
        )
        assert result is not None
        assert result[0].status == FeedbackStatus.REJECTED
        assert result[1] is None
        assert await service.list_knowledge() == []

    asyncio.run(run())
