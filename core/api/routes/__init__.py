"""Agrégation des routeurs API v1."""

from fastapi import APIRouter

from core.api.routes.agents import router as agents_router
from core.api.routes.chat import router as chat_router
from core.api.routes.connect import router as connect_router
from core.api.routes.health import router as health_router
from core.monitoring.routes import router as monitoring_router
from core.api.routes.marketplace import router as marketplace_router
from core.api.routes.missions import router as missions_router
from core.api.routes.mobile_compat import router as mobile_compat_router
from core.api.routes.moderation import router as moderation_router
from core.api.routes.reminders import router as reminders_router
from core.api.routes.followups import router as followups_router
from core.api.routes.memory import router as memory_router
from core.api.routes.notifications import router as notifications_router
from core.api.routes.learning import router as learning_router
from core.api.routes.metrics import router as metrics_router
from core.api.routes.autonomy import router as autonomy_router
from core.api.routes.city import router as city_router
from core.api.routes.tools import router as tools_router
from core.api.routes.webhooks import router as webhooks_router
from core.api.routes.iot import router as iot_router
from core.api.routes.events import router as events_router
from core.api.routes.conversations import router as conversations_router
from core.api.routes.files import router as files_router
from core.api.routes.cases import router as cases_router
from core.api.routes.ecosystem import router as ecosystem_router
from core.api.routes.coordination import router as coordination_router
from core.api.routes.knowledge import router as knowledge_router

api_router = APIRouter()
api_router.include_router(chat_router, prefix="/chat", tags=["chat"])
api_router.include_router(missions_router, prefix="/missions", tags=["missions"])
api_router.include_router(agents_router, prefix="/agents", tags=["agents"])
api_router.include_router(tools_router, prefix="/tools", tags=["tools"])
api_router.include_router(marketplace_router, prefix="/marketplace", tags=["marketplace"])
api_router.include_router(connect_router, prefix="/connect", tags=["connect"])
api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(monitoring_router, prefix="/monitoring", tags=["monitoring"])
api_router.include_router(mobile_compat_router)
api_router.include_router(moderation_router, prefix="/moderation", tags=["moderation"])
api_router.include_router(reminders_router, prefix="/reminders", tags=["reminders"])
api_router.include_router(followups_router, prefix="/follow-ups", tags=["follow-ups"])
api_router.include_router(memory_router, prefix="/memory", tags=["memory"])
api_router.include_router(notifications_router, prefix="/notifications", tags=["notifications"])
api_router.include_router(learning_router, prefix="/learning", tags=["learning"])
api_router.include_router(metrics_router, prefix="/metrics", tags=["metrics"])
api_router.include_router(autonomy_router, prefix="/autonomy", tags=["autonomy"])
api_router.include_router(city_router, prefix="/city", tags=["city-intelligence"])
api_router.include_router(webhooks_router, prefix="/webhooks", tags=["webhooks"])
api_router.include_router(iot_router, prefix="/iot", tags=["iot"])
api_router.include_router(events_router, prefix="/events", tags=["events"])
api_router.include_router(conversations_router, prefix="/conversations", tags=["conversations"])
api_router.include_router(files_router, prefix="/files", tags=["files"])
api_router.include_router(cases_router, prefix="/cases", tags=["cases"])
api_router.include_router(ecosystem_router, prefix="/ecosystem", tags=["ecosystem"])
api_router.include_router(coordination_router, prefix="/coordination", tags=["coordination"])
api_router.include_router(knowledge_router, prefix="/knowledge", tags=["knowledge"])
