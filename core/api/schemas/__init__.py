"""Schémas Pydantic partagés — alignés sur core/types TypeScript."""

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class MissionPriority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"
    P4 = "P4"


class MissionStatus(str, Enum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    WAITING_EXTERNAL = "WAITING_EXTERNAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class AgentStatus(str, Enum):
    PLANNED = "PLANNED"
    ENABLED = "ENABLED"
    DISABLED = "DISABLED"
    MAINTENANCE = "MAINTENANCE"


class HealthStatus(str, Enum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"


class TraceContext(BaseModel):
    request_id: str
    correlation_id: str
    mission_id: str | None = None
    task_id: str | None = None


class UserContext(BaseModel):
    user_id: str
    session_id: str
    tenant_id: str | None = None
    locale: str = "fr-FR"
    timezone: str = "Africa/Lubumbashi"
    roles: list[str] = Field(default_factory=lambda: ["user"])
    # Aucun wildcard implicite : l'autorisation doit venir de l'identité.
    permissions: list[str] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str


class HealthResponse(BaseModel):
    service: str = "tess-api-gateway"
    status: HealthStatus
    version: str


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 3600
    session_id: str


class ChatMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    mode: str = Field(default="assistant", min_length=1, max_length=32)
    analysis_mode: bool = False
    long_thinking: bool = False
    alert_mode: bool = False
    confirmed: bool = False


class ChatRequest(BaseModel):
    """Contrat public `/chat`; `/chat/message` reste rétrocompatible."""

    message: str = Field(min_length=1, max_length=8000)
    # Compatibilité avec les builds frontend plus anciens qui nommaient le
    # champ ``text``. Le contrat canonique reste ``message``.
    text: str | None = Field(default=None, min_length=1, max_length=8000)
    session_id: str | None = None
    mode: str = Field(default="assistant", min_length=1, max_length=32)
    analysis_mode: bool = False
    long_thinking: bool = False
    alert_mode: bool = False
    confirmed: bool = False

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_text_field(cls, value: object) -> object:
        if isinstance(value, dict) and not value.get("message") and value.get("text"):
            return {**value, "message": value["text"]}
        return value


class ChatMessageResponse(BaseModel):
    request_id: str
    session_id: str
    reply: str
    intent_domain: str | None = None
    mission_id: str | None = None
    requires_confirmation: bool = False
    requires_user_input: bool = False
    policy: dict[str, Any] | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class MissionCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=4000)
    priority: MissionPriority = MissionPriority.P3
    intent_id: str | None = None
    assigned_agents: list[str] = Field(default_factory=list, max_length=32)


class MissionTaskSchema(BaseModel):
    task_id: str
    agent_id: str
    tool_id: str | None = None
    status: str
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None


class MissionSchema(BaseModel):
    mission_id: str
    title: str
    description: str
    priority: MissionPriority
    status: MissionStatus
    intent_id: str
    assigned_agents: list[str]
    tasks: list[MissionTaskSchema] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AgentDefinitionSchema(BaseModel):
    id: str
    name: str
    version: str
    domain: str
    description: str
    status: AgentStatus
    permissions: list[str]
    tools: list[str]
    risk_level: RiskLevel = RiskLevel.LOW


class AgentHealthSchema(BaseModel):
    agent_id: str
    status: str
    details: str | None = None


class ToolDefinitionSchema(BaseModel):
    tool_id: str
    name: str
    description: str
    permissions: list[str]
    risk_level: RiskLevel
    confirmation_required: bool = False
    agent_ids: list[str] = Field(default_factory=list)
    effects: list[str] = Field(default_factory=list)
    error_codes: list[str] = Field(default_factory=list)
    result_states: list[str] = Field(default_factory=list)
    timeout_ms: int = 10000
    verification_required: bool = False
    idempotency_supported: bool = False


class ToolRegistrationRequest(BaseModel):
    """Déclaration d'un tool sans secret ni endpoint fournisseur."""

    tool_id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.:-]+$")
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=2000)
    agent_ids: list[str] = Field(default_factory=list, max_length=64)
    permissions: list[str] = Field(default_factory=list, max_length=64)
    risk_level: RiskLevel = RiskLevel.LOW
    confirmation_required: bool = False
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    effects: list[str] = Field(default_factory=list, max_length=32)
    error_codes: list[str] = Field(default_factory=list, max_length=32)
    result_states: list[str] = Field(default_factory=list, max_length=32)
    timeout_ms: int = Field(default=10000, ge=100, le=300000)
    verification_required: bool = False
    idempotency_supported: bool = False


class ToolInvokeRequest(BaseModel):
    """Paramètres d'exécution contrôlée d'un tool enregistré."""

    params: dict[str, Any] = Field(default_factory=dict)
    agent_id: str | None = Field(default=None, min_length=1, max_length=128)
    confirmed: bool = False


class MarketplaceItemSchema(BaseModel):
    id: str
    type: str
    name: str
    description: str
    status: str
    domain: str | None = None


class ConnectedAccountSchema(BaseModel):
    account_id: str
    provider: str
    label: str
    scopes: list[str]
    connected_at: datetime
    status: str


class ConnectedServiceSchema(BaseModel):
    service_id: str
    label: str
    connector_id: str
    status: str
    mode: str
    scopes: list[str] = Field(default_factory=list)
    connected_at: str | None = None
    last_sync_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConnectableServiceSchema(BaseModel):
    service_id: str
    label: str
    connector_id: str
    auth: str


class ConnectServiceRequest(BaseModel):
    scopes: list[str] = Field(default_factory=list)
    auth_token_ref: str | None = None


class ConnectExecuteRequest(BaseModel):
    operation: str
    params: dict[str, Any] = Field(default_factory=dict)


class OAuthConnectRequest(BaseModel):
    provider: str
    redirect_uri: str = Field(min_length=1, max_length=2048)
    code_challenge: str = Field(min_length=43, max_length=128)
    scopes: list[str] = Field(default_factory=list, max_length=64)


class OAuthConnectResponse(BaseModel):
    authorization_url: str
    state: str
    expires_in: int = 300


class SystemHealthComponent(BaseModel):
    name: str
    status: HealthStatus
    latency_ms: float | None = None
    details: str | None = None


class SystemHealthResponse(BaseModel):
    status: HealthStatus
    version: str
    components: list[SystemHealthComponent]
    checked_at: datetime


class WebSocketChatEvent(BaseModel):
    type: str
    payload: dict[str, Any]
    correlation_id: str = Field(default_factory=lambda: str(uuid4()))
