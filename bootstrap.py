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
from core.cases import CaseService
from core.cases.persistence import PostgresCaseStore
from core.situations import SituationStateService
from core.situations.persistence import PostgresSituationStateStore
from core.intelligence.factory import create_llm_provider
from core.api.services.policy import PolicyService
from core.api.state import AppState
from core.audit.backends import PostgresAuditBackend, resolve_audit_backend
from core.audit.logger import AuditLogger
from core.context.engine import ContextEngine
from core.database import db_manager
from core.integrations.connect import ConnectService, get_connect_service
from core.intent.engine import IntentEngine
from core.mission.persistence import attach_mission_persistence, restore_active_missions
from core.monitoring.service import MonitoringService
from core.skills.registry import SkillRegistry, get_skill_registry
from core.tasks.reminders import ReminderService
from core.tasks.followups import FollowUpService
from core.registry.builtin_tools import register_city_tools, register_support_tools
from core.memory.service import UserMemoryService
from core.notifications.service import NotificationService
from core.learning.service import LearningService
from core.knowledge.rag import RAGService
from core.config import get_settings as get_tess_settings
from core.autonomy.gatekeeper import AutonomyGatekeeper
from core.autonomy.models import AutonomyBudget
from core.city.service import CityKnowledgeService
from core.communication.channels import ChannelIngressService
from core.communication.telecom_webhook import TelecomWebhookTool
from core.iot.service import IoTIngestionService
from core.conversations.service import ConversationService
from core.files.service import FileService
from core.ecosystem.service import EcosystemRegistry
from core.ecosystem.persistence import PostgresEcosystemStore
from core.coordination.service import CoordinationService
from core.coordination.persistence import PostgresCoordinationStore
from core.coordination.transport import WebhookCommunicationTransport
from core.persistence import (
    PostgresLearningStore,
    PostgresChannelMessageStore,
    PostgresIoTReadingStore,
    PostgresMonitoringStore,
    PostgresReminderStore,
    PostgresFollowUpStore,
    PostgresNotificationStore,
    PostgresUserMemoryStore,
    PostgresConversationStore,
)

if TYPE_CHECKING:
    from core.orchestrator.orchestrator import TessOrchestrator

logger = logging.getLogger(__name__)

# Le runtime métier actif expose cinq agents spécialisés, dont les appels.
# Les composants Core (planning, policy, audit, supervision) ne sont pas des
# agents métier et ne sont pas comptés dans ce contrat.
EXPECTED_AGENT_COUNT = 5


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
    followups: FollowUpService
    memory: UserMemoryService
    notifications: NotificationService
    learning: LearningService
    gatekeeper: AutonomyGatekeeper
    city: CityKnowledgeService
    channel_ingress: ChannelIngressService
    iot: IoTIngestionService
    conversations: ConversationService
    files: FileService
    ecosystem: EcosystemRegistry
    coordination: CoordinationService
    rag: RAGService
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
            followups=self.followups,
            memory=self.memory,
            notifications=self.notifications,
            learning=self.learning,
            gatekeeper=self.gatekeeper,
            city=self.city,
            channel_ingress=self.channel_ingress,
            iot=self.iot,
            conversations=self.conversations,
            files=self.files,
            ecosystem=self.ecosystem,
            coordination=self.coordination,
            rag=self.rag,
        )


async def connect_database(*, timeout: float = 10.0) -> bool:
    """Connecte PostgreSQL et vérifie la disponibilité."""
    try:
        if not db_manager.is_connected:
            # Aligne le timeout du driver avec celui du bootstrap. Sans cela,
            # asyncpg peut conserver sa valeur par défaut après l'expiration
            # de wait_for et retarder inutilement le démarrage de l'API.
            db_manager.connect(connect_args={"timeout": max(0.5, timeout)})
        return await asyncio.wait_for(db_manager.health_check(), timeout=timeout)
    except Exception:
        # Un moteur SQLAlchemy créé mais incapable de répondre ne doit pas
        # rester marqué connecté : sinon l'audit choisit PostgreSQL et
        # échoue à nouveau au shutdown au lieu de rester en mémoire.
        try:
            await db_manager.disconnect()
        except Exception:
            logger.debug("Nettoyage du moteur PostgreSQL échoué", exc_info=True)
        logger.warning(
            "PostgreSQL indisponible — mode dégradé (mémoire): %s:%s/%s",
            db_manager.settings.host,
            db_manager.settings.port,
            db_manager.settings.name,
        )
        logger.debug("Détail de l'échec PostgreSQL", exc_info=True)
        return False


def _wire_audit(db_available: bool, orchestrator: TessOrchestrator) -> AuditLogger:
    """Configure l'audit — PostgreSQL si DB disponible, sinon mémoire."""
    backend = PostgresAuditBackend(db_manager) if db_available else resolve_audit_backend()
    audit_logger = AuditLogger(backend=backend)
    orchestrator.audit_logger = audit_logger
    if orchestrator.action_gate is not None:
        orchestrator.action_gate._audit = audit_logger
    return audit_logger


async def bootstrap_platform(
    *,
    connect_db: bool = True,
    autonomy_budget: AutonomyBudget | None = None,
) -> TessPlatformBootstrap:
    """
    Bootstrap complet TESS — un seul point d'entrée.

    1. DB connect
    2. Register ALL agents
    3. Tool registry + event bus (via bootstrap_tess)
    4. Orchestrator
    5. Audit + Policy + Monitoring
    """
    db_available = await connect_database() if connect_db else False
    platform_settings = get_tess_settings().platform
    if autonomy_budget is None:
        autonomy_budget = AutonomyBudget(
            max_steps=platform_settings.autonomy_max_steps,
            max_parallel_steps=platform_settings.autonomy_max_parallel_steps,
            max_runtime_seconds=platform_settings.autonomy_max_runtime_seconds,
            max_external_calls=platform_settings.autonomy_max_external_calls,
            max_retries_per_step=platform_settings.autonomy_max_retries_per_step,
        )

    # Keep one model/provider instance across Core classification/planning and
    # final dialogue generation; the configured provider remains the only one.
    llm_provider = create_llm_provider()
    gatekeeper = AutonomyGatekeeper()
    tess = bootstrap_tess(
        llm_provider=llm_provider,
        gatekeeper=gatekeeper,
        autonomy_budget=autonomy_budget,
    )
    if db_available:
        from core.events.outbox import PostgresOutboxStore

        tess.event_bus.set_outbox_writer(PostgresOutboxStore(db_manager).append)
    audit_logger = _wire_audit(db_available, tess.orchestrator)

    mission_persistence_attached = False
    if db_available:
        try:
            await restore_active_missions(db_manager, tess.orchestrator.mission_system)
            attach_mission_persistence(tess.orchestrator.mission_system, db_manager)
            mission_persistence_attached = True
        except Exception:
            logger.warning("Persistance missions ORM indisponible", exc_info=True)

    policy = PolicyService(tess.orchestrator.policy_engine, tess.orchestrator.permission_engine)
    identity = IdentityService(db_available=db_available)
    context_engine = ContextEngine()
    intent_engine = IntentEngine()
    situation_states = SituationStateService(
        store=PostgresSituationStateStore(db_manager) if db_available else None
    )
    case_service = CaseService(
        store=PostgresCaseStore(db_manager) if db_available else None,
        situation_service=situation_states,
        event_bus=tess.event_bus,
    )
    tess.tool_registry.set_confirmation_consumer(case_service.consume_pending_action)

    orchestrator = OrchestratorService(
        tess.orchestrator,
        context_engine=context_engine,
        # Le Core possède le registre actif; ne recréons pas un second moteur
        # d'intentions avec une table de routage différente.
        intent_engine=tess.orchestrator.intent_engine,
        llm_provider=llm_provider,
        case_service=case_service,
    )

    skill_registry: SkillRegistry = get_skill_registry()
    connect: ConnectService = ConnectService(platform_settings=platform_settings)
    orchestrator.bind_connect_service(connect)
    ecosystem = EcosystemRegistry(
        store=PostgresEcosystemStore(db_manager) if db_available else None
    )
    orchestrator.bind_ecosystem(ecosystem)
    connector_settings = get_tess_settings().connectors
    telecom_tool = TelecomWebhookTool(
        connector_settings.telecom_api_url,
        connector_settings.telecom_api_key,
        production=str(platform_settings.external_mode).upper() == "PRODUCTION",
        mode=str(platform_settings.external_mode).upper(),
        case_service=case_service,
    )
    for tool_id in ("make_call", "send_sms", "push_notification", "send_notification"):
        if tess.tool_registry.get(tool_id) is None:
            continue
        tess.tool_registry.bind_handler(
            tool_id,
            lambda user_id, params, context, selected_tool=tool_id: telecom_tool(
                user_id, params, context, tool_id=selected_tool
            ),
        )
    communication_transport = None
    if connector_settings.messaging_api_url:
        communication_transport = WebhookCommunicationTransport(
            connector_settings.messaging_api_url,
            connector_settings.messaging_api_key,
            production=str(get_tess_settings().platform.external_mode).upper() == "PRODUCTION",
        )
    coordination = CoordinationService(
        ecosystem,
        store=PostgresCoordinationStore(db_manager) if db_available else None,
        case_service=orchestrator.case_service,
        transport=communication_transport,
        event_bus=tess.event_bus,
    )
    orchestrator.bind_coordination(coordination)
    coordination.bind_response_handler(orchestrator.handle_coordination_response)

    monitoring = tess.monitoring or MonitoringService(event_bus=tess.event_bus)
    monitoring.metrics_store.alert_store = (
        PostgresMonitoringStore(db_manager) if db_available else None
    )
    monitoring.initialize(connect_service=connect, db_available=db_available)
    reminder_store = PostgresReminderStore(db_manager) if db_available else None
    learning_store = PostgresLearningStore(db_manager) if db_available else None
    reminders = ReminderService(event_bus=tess.event_bus, store=reminder_store)
    followup_store = PostgresFollowUpStore(db_manager) if db_available else None
    notification_store = PostgresNotificationStore(db_manager) if db_available else None
    memory_store = PostgresUserMemoryStore(db_manager) if db_available else None
    followups = FollowUpService(event_bus=tess.event_bus, store=followup_store)
    followups.set_due_handler(orchestrator.handle_follow_up_due)
    followups.start_watcher()

    async def create_coordination_followup(request, due_at):
        return await followups.create(
            user_id=request.user_id,
            description=(
                f"Réévaluer la coordination {request.request_id} : "
                f"attendre ou traiter les réponses pour {request.capability}."
            ),
            case_id=request.case_id,
            due_at=due_at,
            idempotency_key=f"coordination:{request.request_id}",
        )

    coordination.bind_followup_creator(create_coordination_followup)
    memory = UserMemoryService(event_bus=tess.event_bus, store=memory_store)
    notifications = NotificationService(event_bus=tess.event_bus, store=notification_store)
    follow_up_plugin = tess.agent_registry.get("follow-up-agent")
    if follow_up_plugin is not None:
        bind_follow_up = getattr(follow_up_plugin, "bind_follow_up_service", None)
        if callable(bind_follow_up):
            bind_follow_up(followups)
        if hasattr(follow_up_plugin, "event_bus"):
            follow_up_plugin.event_bus = tess.event_bus
    reminder_plugin = tess.agent_registry.get("reminder-agent")
    if reminder_plugin is not None:
        bind_reminders = getattr(reminder_plugin, "bind_reminder_service", None)
        if callable(bind_reminders):
            bind_reminders(reminders)
        if hasattr(reminder_plugin, "event_bus"):
            reminder_plugin.event_bus = tess.event_bus
    learning = LearningService(
        event_bus=tess.event_bus,
        store=learning_store,
        knowledge_index=tess.orchestrator.memory.vector,
    )
    rag = RAGService(store=tess.orchestrator.memory.vector)
    orchestrator.bind_rag(rag)
    register_support_tools(
        tess.tool_registry,
        case_service=orchestrator.case_service,
        followups=followups,
        rag=rag,
    )
    from core.knowledge.local_graph import GomaLocalGraph

    # Une base disponible est l'autorité du modèle territorial. Le seed local
    # reste uniquement le mode dégradé/tests et ne doit pas masquer une base
    # geo vide ou incomplète.
    city = CityKnowledgeService(GomaLocalGraph(seed=not db_available))
    if db_available:
        try:
            await city.hydrate_from_database(db_manager)
        except Exception:
            logger.warning("Chargement du modèle geo Supabase échoué", exc_info=True)
    register_city_tools(
        tess.tool_registry,
        city=city,
        case_service=orchestrator.case_service,
    )
    from agents.extensions import validate_registered_agent_contracts

    validate_registered_agent_contracts(tess.agent_registry, tess.tool_registry)
    channel_store = PostgresChannelMessageStore(db_manager) if db_available else None
    channel_ingress = ChannelIngressService(orchestrator, tess.event_bus, store=channel_store)
    iot_store = PostgresIoTReadingStore(db_manager) if db_available else None
    iot = IoTIngestionService(tess.event_bus, store=iot_store)
    conversation_store = PostgresConversationStore(db_manager) if db_available else None
    conversations = ConversationService(store=conversation_store)
    files = FileService()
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
        followups=followups,
        memory=memory,
        notifications=notifications,
        learning=learning,
        gatekeeper=gatekeeper,
        city=city,
        channel_ingress=channel_ingress,
        iot=iot,
        conversations=conversations,
        files=files,
        ecosystem=ecosystem,
        coordination=coordination,
        rag=rag,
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
        await platform.followups.close()
        platform.notifications.close()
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
