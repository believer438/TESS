"""Modèles contexte, mémoire et intent — complément de core.types.common."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from core.types.common import MissionPriority, RiskLevel


class IntentSeverity(StrEnum):
    INFO = "INFO"
    ROUTINE = "ROUTINE"
    ELEVATED = "ELEVATED"
    URGENT = "URGENT"
    EMERGENCY = "EMERGENCY"


class GeoContext(BaseModel):
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    city: str | None = None
    district: str | None = None
    place_label: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeviceContext(BaseModel):
    device_id: str
    platform: str = "unknown"
    app_version: str = "0.0.0"
    online: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class PositionContext(BaseModel):
    geo: GeoContext | None = None
    heading: float | None = None
    speed_mps: float | None = None


class ScreenContext(BaseModel):
    screen_id: str
    active_panel: str | None = None
    visible_sheets: list[str] = Field(default_factory=list)
    displayed_destination: dict[str, Any] | None = None
    displayed_entity: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserContext(BaseModel):
    user_id: str
    session_id: str
    locale: str = "fr-CD"
    timezone: str = "Africa/Lubumbashi"
    roles: list[str] = Field(default_factory=lambda: ["user"])
    permissions: list[str] = Field(default_factory=list)


class ConversationTurn(BaseModel):
    role: str
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    entities: dict[str, Any] = Field(default_factory=dict)


class ConversationContext(BaseModel):
    conversation_id: str
    turns: list[ConversationTurn] = Field(default_factory=list)
    last_intent: str | None = None
    active_mission_id: str | None = None
    resolved_entities: dict[str, Any] = Field(default_factory=dict)


class MissionContext(BaseModel):
    mission_id: str | None = None
    title: str | None = None
    status: str | None = None
    priority: MissionPriority | None = None


class TessContext(BaseModel):
    session_id: str
    user: UserContext
    screen: ScreenContext
    conversation: ConversationContext
    position: PositionContext = Field(default_factory=PositionContext)
    device: DeviceContext | None = None
    mission: MissionContext = Field(default_factory=MissionContext)
    permissions: list[str] = Field(default_factory=list)
    geo: GeoContext | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ResolvedReference(BaseModel):
    phrase: str
    resolved_to: str
    value: Any
    source: str
    confidence: float = Field(ge=0.0, le=1.0)


class IntentResult(BaseModel):
    intent_id: str
    raw_text: str
    intent_type: str
    classified_domain: str
    confidence: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel
    severity: IntentSeverity
    requires_confirmation: bool = False
    action_requested: bool = False
    requested_action: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    location_required: bool = False
    required_agents: list[str] = Field(default_factory=list)
    suggested_workflow: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
