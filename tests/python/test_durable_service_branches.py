from datetime import UTC, datetime, timedelta

import pytest

from core.learning.service import FeedbackEntry, LearningService
from core.monitoring.metrics_store import MetricsStore
from agents.surveillance.models import AnomalyType, MonitoringAlert
from core.tasks.reminders import Reminder, ReminderService, ReminderStatus


class FakeReminderStore:
    def __init__(self) -> None:
        self.items: dict[str, Reminder] = {}

    async def save(self, reminder: Reminder) -> None:
        self.items[reminder.reminder_id] = reminder

    async def list_for_user(self, user_id: str) -> list[Reminder]:
        return [item for item in self.items.values() if item.user_id == user_id]

    async def get_for_user(self, reminder_id: str, user_id: str) -> Reminder | None:
        item = self.items.get(reminder_id)
        return item if item is not None and item.user_id == user_id else None

    async def list_due(
        self, now: datetime, user_id: str | None = None
    ) -> list[Reminder]:
        return [
            item
            for item in self.items.values()
            if item.status == ReminderStatus.PENDING
            and item.due_at <= now
            and (user_id is None or item.user_id == user_id)
        ]


class FakeLearningStore:
    def __init__(self) -> None:
        self.feedback: dict[str, FeedbackEntry] = {}
        self.knowledge: dict[str, object] = {}

    async def save_feedback(self, entry: FeedbackEntry) -> None:
        self.feedback[entry.feedback_id] = entry

    async def get_feedback(self, feedback_id: str) -> FeedbackEntry | None:
        return self.feedback.get(feedback_id)

    async def list_feedback_for_user(self, user_id: str) -> list[FeedbackEntry]:
        return [item for item in self.feedback.values() if item.user_id == user_id]

    async def save_knowledge(self, knowledge) -> None:
        self.knowledge[knowledge.knowledge_id] = knowledge

    async def list_knowledge(self, domain: str | None = None) -> list:
        values = list(self.knowledge.values())
        return [item for item in values if domain is None or item.domain == domain]


class FakeAlertStore:
    def __init__(self) -> None:
        self.items: list[MonitoringAlert] = []

    async def add_alert(self, alert: MonitoringAlert) -> None:
        self.items.append(alert)

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]:
        return self.items[-limit:]


@pytest.mark.asyncio
async def test_reminder_service_uses_durable_store_for_restart_safe_operations() -> None:
    store = FakeReminderStore()
    service = ReminderService(store=store)
    reminder = await service.create(
        user_id="user-1",
        message="Suivre le signal",
        due_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    assert (await service.list_for_user("user-1"))[0].reminder_id == reminder.reminder_id
    completed = await service.complete(reminder.reminder_id, "user-1")
    assert completed is not None
    assert completed.status == ReminderStatus.COMPLETED


@pytest.mark.asyncio
async def test_learning_service_persists_review_and_promoted_knowledge() -> None:
    store = FakeLearningStore()
    service = LearningService(store=store)
    entry = await service.submit(
        FeedbackEntry(
            user_id="user-1",
            prompt="Question",
            answer="Réponse",
            correction="Correction vérifiée",
            domain="city",
        )
    )
    reviewed, knowledge = await service.review(
        entry.feedback_id,
        reviewer_id="reviewer-1",
        approve=True,
        reason="Vérifié",
    )
    assert reviewed is not None
    assert knowledge is not None
    assert store.feedback[entry.feedback_id].status.value == "APPROVED"
    assert knowledge.knowledge_id in store.knowledge


@pytest.mark.asyncio
async def test_metrics_store_delegates_alerts_to_durable_store() -> None:
    durable = FakeAlertStore()
    store = MetricsStore(alert_store=durable)
    alert = MonitoringAlert(
        alert_id="alert-1",
        severity="WARNING",
        anomaly_type=AnomalyType.SUSPICIOUS_ACTIVITY,
        source="watchdog-agent",
        message="Signal à vérifier",
        timestamp=datetime.now(UTC),
    )
    await store.add_alert(alert)
    assert (await store.list_alerts())[0].alert_id == "alert-1"
    assert store._alerts == []
