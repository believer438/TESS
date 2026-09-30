"""
TESS Platform Bootstrap — point d'entrée unique au démarrage.

Séquence :
    DB connect → register ALL agents → tool registry → event bus
    → orchestrator → audit → policy → monitoring

Usage (depuis T.E.S.S/) :
    PYTHONPATH=. python -c "import asyncio; from bootstrap import bootstrap_platform; ..."
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from agents.bootstrap import agent_count as count_registered_agents
from agents.tess_bootstrap import TessBootstrap, bootstrap_tess
from core.api.services.identity import IdentityService
from core.api.services.orchestrator import OrchestratorService
from core.api.services.policy import PolicyService
from core.api.state import AppState
from core.audit.backends import PostgresAuditBackend, resolve_audit_backend
from core.audit.logger import AuditLogger
from core.context.engine import ContextEngine
from core.database import db_manager
from core.integrations.connect import ConnectService, get_connect_service
from core.intent.engine import IntentEngine
from core.mission.persistence import attach_mission_persistence
from core.monitoring.service import MonitoringService
from core.skills.registry import SkillRegistry, get_skill_registry
from core.tasks.reminders import ReminderService
from core.learning.service import LearningService
from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.city.service import CityKnowledgeService
from core.communication.channels import ChannelIngressService
from core.iot.service import IoTIngestionService
from core.persistence import (
    PostgresLearningStore,
    PostgresChannelMessageStore,
    PostgresIoTReadingStore,
    PostgresMonitoringStore,
    PostgresReminderStore,
)

if TYPE_CHECKING:
    from core.orchestrator.orchestrator import TessOrchestrator

logger = logging.getLogger(__name__)

# Core (12) + domaines (44) + surveillance — voir agents/tess_bootstrap.py
EXPECTED_AGENT_COUNT = 57


@dataclass
class TessPlatformBootstrap:
    """État complet initialisé — prêt pour l'API Gateway."""

    db_available: bool
    tess: TessBootstrap
    identity: IdentityService
    policy: PolicyService
    orchestrator: OrchestratorService
    audit_logger: AuditLogger
    context_engine: ContextEngine
    intent_engine: IntentEngine
    skill_registry: SkillRegistry
    connect: ConnectService
    monitoring: MonitoringService
    reminders: ReminderService
    learning: LearningService
    gatekeeper: AutonomyGatekeeper
    city: CityKnowledgeService
    channel_ingress: ChannelIngressService
    iot: IoTIngestionService
    _mission_persistence_attached: bool = field(default=False, repr=False)

    @property
    def agent_registry(self):
        return self.tess.agent_registry

    @property
    def core_agent_registry(self):
        return self.tess.core_agent_registry

    @property
    def tool_registry(self):
        return self.tess.tool_registry

    @property
    def event_bus(self):
        return self.tess.event_bus

    @property
    def workflow_engine(self):
        return self.tess.workflow_engine

    @property
    def policy_engine(self):
        return self.tess.orchestrator.policy_engine

    @property
    def permission_engine(self):
        return self.tess.orchestrator.permission_engine

    @property
    def core_orchestrator(self) -> TessOrchestrator:
        return self.tess.orchestrator

    def agent_count(self) -> int:
        return count_registered_agents(self.tess.agents_bootstrap)

    def summary(self) -> dict:
        return {
            "db_available": self.db_available,
            "agents": self.agent_count(),
            "tools": self.tess.tool_count(),
            "workflows": self.tess.workflow_engine.list_workflows(),
            "audit_backend": type(self.audit_logger._backend).__name__,
            "mission_persistence": self._mission_persistence_attached,
        }

    def to_app_state(self) -> AppState:
        return AppState(
            identity=self.identity,
            policy=self.policy,
            orchestrator=self.orchestrator,
            agent_registry=self.tess.agent_registry,
            core_agent_registry=self.tess.core_agent_registry,
            tool_registry=self.tess.tool_registry,
            workflow_engine=self.tess.workflow_engine,
            skill_registry=self.skill_registry,
            connect=self.connect,
            context_engine=self.context_engine,
            intent_engine=self.intent_engine,
            db_available=self.db_available,
            bootstrap=self.tess,
            monitoring=self.monitoring,
            reminders=self.reminders,
            learning=self.learning,
            gatekeeper=self.gatekeeper,
            city=self.city,
            channel_ingress=self.channel_ingress,
            iot=self.iot,
        )


async def connect_database(*, timeout: float = 2.0) -> bool:
    """Connecte PostgreSQL et vérifie la disponibilité."""
    try:
        if not db_manager.is_connected:
            db_manager.connect()
        return await asyncio.wait_for(db_manager.health_check(), timeout=timeout)
    except Exception:
        # Un moteur SQLAlchemy créé mais incapable de répondre ne doit pas
        # rester marqué connecté : sinon l'audit choisit PostgreSQL et
        # échoue à nouveau au shutdown au lieu de rester en mémoire.
        try:
            await db_manager.disconnect()
        except Exception:
            logger.debug("Nettoyage du moteur PostgreSQL échoué", exc_info=True)
        logger.warning("PostgreSQL indisponible — mode dégradé (mémoire)", exc_info=True)
        return False


def _wire_audit(db_available: bool, orchestrator: TessOrchestrator) -> AuditLogger:
    """Configure l'audit — PostgreSQL si DB disponible, sinon mémoire."""
    backend = PostgresAuditBackend(db_manager) if db_available else resolve_audit_backend()
    audit_logger = AuditLogger(backend=backend)
    orchestrator.audit_logger = audit_logger
    if orchestrator.action_gate is not None:
        orchestrator.action_gate._audit = audit_logger
    return audit_logger


async def bootstrap_platform(*, connect_db: bool = True) -> TessPlatformBootstrap:
    """
    Bootstrap complet TESS — un seul point d'entrée.

    1. DB connect
    2. Register ALL agents
    3. Tool registry + event bus (via bootstrap_tess)
    4. Orchestrator
    5. Audit + Policy + Monitoring
    """
    db_available = await connect_database() if connect_db else False

    tess = bootstrap_tess()
    if db_available:
        from core.events.outbox import PostgresOutboxStore

        tess.event_bus.set_outbox_writer(PostgresOutboxStore(db_manager).append)
    audit_logger = _wire_audit(db_available, tess.orchestrator)

    mission_persistence_attached = False
    if db_available:
        try:
            attach_mission_persistence(tess.orchestrator.mission_system, db_manager)
            mission_persistence_attached = True
        except Exception:
            logger.warning("Persistance missions ORM indisponible", exc_info=True)

    policy = PolicyService(tess.orchestrator.policy_engine, tess.orchestrator.permission_engine)
    identity = IdentityService(db_available=db_available)
    context_engine = ContextEngine()
    intent_engine = IntentEngine()

    orchestrator = OrchestratorService(
        tess.orchestrator,
        context_engine=context_engine,
        intent_engine=intent_engine,
    )

    skill_registry: SkillRegistry = get_skill_registry()
    connect: ConnectService = get_connect_service()

    monitoring = tess.monitoring or MonitoringService(event_bus=tess.event_bus)
    monitoring.metrics_store.alert_store = (
        PostgresMonitoringStore(db_manager) if db_available else None
    )
    monitoring.initialize(connect_service=connect, db_available=db_available)
    reminder_store = PostgresReminderStore(db_manager) if db_available else None
    learning_store = PostgresLearningStore(db_manager) if db_available else None
    reminders = ReminderService(event_bus=tess.event_bus, store=reminder_store)
    learning = LearningService(event_bus=tess.event_bus, store=learning_store)
    gatekeeper = AutonomyGatekeeper()
    city = CityKnowledgeService()
    channel_store = PostgresChannelMessageStore(db_manager) if db_available else None
    channel_ingress = ChannelIngressService(orchestrator, tess.event_bus, store=channel_store)
    iot_store = PostgresIoTReadingStore(db_manager) if db_available else None
    iot = IoTIngestionService(tess.event_bus, store=iot_store)
    await iot.restore()
    monitoring.reminders = reminders
    monitoring.attach()

    platform = TessPlatformBootstrap(
        db_available=db_available,
        tess=tess,
        identity=identity,
        policy=policy,
        orchestrator=orchestrator,
        audit_logger=audit_logger,
        context_engine=context_engine,
        intent_engine=intent_engine,
        skill_registry=skill_registry,
        connect=connect,
        monitoring=monitoring,
        reminders=reminders,
        learning=learning,
        gatekeeper=gatekeeper,
        city=city,
        channel_ingress=channel_ingress,
        iot=iot,
        _mission_persistence_attached=mission_persistence_attached,
    )

    agents = platform.agent_count()
    logger.info(
        "TESS bootstrap OK — agents=%s tools=%s db=%s audit=%s missions_orm=%s",
        agents,
        tess.tool_count(),
        db_available,
        type(audit_logger._backend).__name__,
        mission_persistence_attached,
    )
    if agents < EXPECTED_AGENT_COUNT:
        logger.warning(
            "Nombre d'agents (%s) inférieur à l'attendu (%s)",
            agents,
            EXPECTED_AGENT_COUNT,
        )

    return platform


async def shutdown_platform(platform: TessPlatformBootstrap | None) -> None:
    """Arrêt gracieux — flush audit et déconnexion DB."""
    if platform is not None:
        try:
            await platform.audit_logger.flush()
        except Exception:
            logger.exception("Échec flush audit au shutdown")
    if db_manager.is_connected:
        await db_manager.disconnect()


__all__ = [
    "EXPECTED_AGENT_COUNT",
    "TessPlatformBootstrap",
    "bootstrap_platform",
    "connect_database",
    "shutdown_platform",
]
