"""Registre central des modèles ORM par domaine."""

from core.database.models.audit import AuditLog
from core.database.models.commerce import Merchant, Order, OrderItem, Product
from core.database.models.core import Conversation, Event, Message, Mission, Task
from core.database.models.devices import DeviceCapability, DeviceRegistry, DeviceTelemetry
from core.database.models.geo import Building, Landmark, Observation, Place, PlaceRelation, Road
from core.database.models.identity import (
    ConnectedAccount,
    Consent,
    Device,
    OAuthAuthorizationCode,
    OAuthClient,
    Profile,
    Session,
    User,
)
from core.database.models.legal import LegalCase, LegalDocument, LegalReference
from core.database.models.organizations import Membership, Organization, OrganizationRole
from core.database.models.security import (
    Approval,
    Permission,
    Policy,
    Role,
    RolePermission,
    Scope,
)
from core.database.models.runtime import (
    AgentRecord, DataLineage, DeadLetterJob, FeatureFlag, MemoryPartition, MemoryRecord,
    ModelProviderConfig, OutboxEvent, TaskRun, ToolRecord, WebhookDelivery, WorkflowRecord,
)

__all__ = [
    # identity
    "User",
    "Profile",
    "Session",
    "Device",
    "Consent",
    "ConnectedAccount",
    "OAuthClient",
    "OAuthAuthorizationCode",
    # core
    "Conversation",
    "Message",
    "Mission",
    "Task",
    "Event",
    # security
    "Role",
    "Permission",
    "RolePermission",
    "Scope",
    "Policy",
    "Approval",
    # organizations
    "Organization",
    "OrganizationRole",
    "Membership",
    # audit
    "AuditLog",
    # geo
    "Place",
    "PlaceRelation",
    "Road",
    "Building",
    "Landmark",
    "Observation",
    # legal
    "LegalCase",
    "LegalDocument",
    "LegalReference",
    # commerce
    "Merchant",
    "Product",
    "Order",
    "OrderItem",
    # devices
    "DeviceRegistry",
    "DeviceCapability",
    "DeviceTelemetry",
    # runtime
    "AgentRecord", "ToolRecord", "WorkflowRecord", "ModelProviderConfig",
    "MemoryPartition", "MemoryRecord", "TaskRun", "OutboxEvent", "DeadLetterJob",
    "WebhookDelivery", "DataLineage", "FeatureFlag",
]
