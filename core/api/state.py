"""État applicatif partagé — initialisé au lifespan."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from agents.base.registry import InMemoryAgentRegistry
from core.api.services.identity import IdentityService
from core.api.services.orchestrator import OrchestratorService
from core.api.services.policy import PolicyService
from core.context.engine import ContextEngine
from core.integrations.connect import ConnectService
from core.intent.engine import IntentEngine
from core.registry.agent_registry import AgentRegistry
from core.registry.tool_registry import InMemoryToolRegistry
from core.skills.registry import SkillRegistry

if TYPE_CHECKING:
    from agents.tess_bootstrap import TessBootstrap
    from core.monitoring.service import MonitoringService
    from workflows.engine import WorkflowEngine
    from core.tasks.reminders import ReminderService
    from core.tasks.followups import FollowUpService
    from core.memory.service import UserMemoryService
    from core.notifications.service import NotificationService
    from core.learning.service import LearningService
    from core.autonomy.gatekeeper import AutonomyGatekeeper
    from core.city.service import CityKnowledgeService
    from core.communication.channels import ChannelIngressService
    from core.iot.service import IoTIngestionService
    from core.conversations.service import ConversationService
    from core.files.service import FileService
    from core.ecosystem.service import EcosystemRegistry
    from core.coordination.service import CoordinationService
    from core.knowledge.rag import RAGService


@dataclass
class AppState:
    identity: IdentityService
    policy: PolicyService
    orchestrator: OrchestratorService
    agent_registry: InMemoryAgentRegistry
    core_agent_registry: AgentRegistry
    tool_registry: InMemoryToolRegistry
    workflow_engine: WorkflowEngine
    skill_registry: SkillRegistry | None = None
    connect: ConnectService | None = None
    context_engine: ContextEngine | None = None
    intent_engine: IntentEngine | None = None
    db_available: bool = False
    bootstrap: TessBootstrap | None = field(default=None, repr=False)
    monitoring: MonitoringService | None = None
    reminders: ReminderService | None = None
    followups: FollowUpService | None = None
    memory: UserMemoryService | None = None
    notifications: NotificationService | None = None
    learning: LearningService | None = None
    gatekeeper: AutonomyGatekeeper | None = None
    city: CityKnowledgeService | None = None
    channel_ingress: ChannelIngressService | None = None
    iot: IoTIngestionService | None = None
    conversations: ConversationService | None = None
    files: FileService | None = None
    ecosystem: EcosystemRegistry | None = None
    coordination: CoordinationService | None = None
    rag: RAGService | None = None
