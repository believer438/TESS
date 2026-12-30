"""Tests smoke de la couche Python TESS — connecteurs et intégrations."""

import pytest

from connectors.registry import get_connector_registry
from connectors.ecommerce.connector import EcommerceConnector, EcommerceMockProvider
from connectors.hospital.connector import HospitalMockProvider
from connectors.messaging.connector import MessagingMockProvider
from connectors.telecom.connector import TelecomMockProvider
from connectors.university.connector import UniversityMockProvider
from core.integrations.connect import ServiceConnectionStatus, get_connect_service
from core.knowledge.local_graph import get_local_graph
from core.registry.platform import bootstrap_platform
from core.registry.tool_registry import get_tool_registry, validate_connector_tool_coverage
from core.skills.registry import get_skill_registry


def test_connector_registry_loads_all_connectors():
    registry = get_connector_registry()
    connectors = registry.list_connectors()
    assert len(connectors) == 10
    ids = {c.connector_id for c in connectors}
    assert "maps" in ids
    assert "banking" in ids
    assert "emergency" in ids


def test_maps_connector_fallback_chain():
    registry = get_connector_registry()
    result = registry.execute("maps", "geocode", {"query": "Katindo"})
    assert result.status.value == "UNAVAILABLE"
    assert result.verified is False
    assert result.data == {"status": "NOT_EXECUTED"}
    assert result.error_code == "MAP_PROVIDER_NOT_CONFIGURED"


def test_banking_mock_never_returns_synthetic_financial_data():
    registry = get_connector_registry()
    for operation in (
        "read_balance", "read_transactions", "payment_status", "create_payment_request"
    ):
        result = registry.execute("banking", operation, {})
        assert result.status.value == "UNAVAILABLE"
        assert result.verified is False
        assert result.data == {"status": "NOT_EXECUTED"}
        assert result.error_code == "BANKING_PROVIDER_NOT_CONFIGURED"


def test_ecommerce_mock_never_returns_synthetic_catalog_or_order_data(monkeypatch):
    monkeypatch.delenv("TESS_CONNECTOR_ECOMMERCE_API_URL", raising=False)
    provider = EcommerceMockProvider()
    connector = EcommerceConnector()

    assert connector.mode.value == "MOCK"
    assert provider.available is True
    for operation in connector.supported_operations():
        result = provider.execute(operation, {})
        assert result.status.value == "UNAVAILABLE"
        assert result.verified is False
        assert result.data == {"status": "NOT_EXECUTED"}
        assert result.error_code == "BMARKET_PROVIDER_NOT_CONFIGURED"


def test_ecommerce_real_provider_configuration_is_not_masked_by_mock(monkeypatch):
    monkeypatch.setenv("TESS_CONNECTOR_ECOMMERCE_API_URL", "https://bmarket.example")
    connector = EcommerceConnector()
    mock = EcommerceMockProvider()

    assert connector.mode.value == "PRODUCTION"
    assert mock.available is False


def test_unconfigured_hospital_provider_does_not_invent_contacts_or_callbacks():
    provider = HospitalMockProvider()
    for operation in ("search_hospitals", "get_contact", "request_callback"):
        result = provider.execute(operation, {})
        assert result.status.value == "UNAVAILABLE"
        assert result.verified is False
        assert result.data == {"status": "NOT_EXECUTED"}
        assert result.error_code == "HOSPITAL_PROVIDER_NOT_CONFIGURED"


def test_unconfigured_university_provider_does_not_invent_institutions_or_schedules():
    provider = UniversityMockProvider()
    for operation in ("search_institutions", "get_schedules", "get_contact"):
        result = provider.execute(operation, {})
        assert result.status.value == "UNAVAILABLE"
        assert result.verified is False
        assert result.data == {"status": "NOT_EXECUTED"}
        assert result.error_code == "UNIVERSITY_PROVIDER_NOT_CONFIGURED"


def test_unconfigured_messaging_and_telecom_do_not_forge_personal_data_or_delivery():
    providers = (
        (MessagingMockProvider(), ("send_message", "list_conversations", "get_thread"), "MESSAGING_PROVIDER_NOT_CONFIGURED"),
        (TelecomMockProvider(), ("send_sms", "initiate_call", "push_notification"), "TELECOM_PROVIDER_NOT_CONFIGURED"),
    )
    for provider, operations, error_code in providers:
        for operation in operations:
            result = provider.execute(operation, {})
            assert result.status.value == "UNAVAILABLE"
            assert result.verified is False
            assert result.data == {"status": "NOT_EXECUTED"}
            assert result.error_code == error_code


def test_connect_service_user_services():
    service = get_connect_service()
    user_services = service.list_user_services("user_demo")
    assert len(user_services) == 10
    maps = next(s for s in user_services if s.service_id == "maps")
    assert maps.status == ServiceConnectionStatus.CONNECTED


def test_connect_service_requires_auth():
    service = get_connect_service()
    banking = service.connect("user_demo", "banking")
    assert banking.status == ServiceConnectionStatus.REQUIRES_AUTH


def test_skill_registry_defaults():
    registry = get_skill_registry()
    skills = registry.list_skills()
    assert len(skills) >= 5
    hospital = registry.get("hospital_search")
    assert hospital is not None
    assert "search_hospitals" in hospital.manifest.tools


def test_goma_local_graph():
    graph = get_local_graph()
    stats = graph.stats()
    assert stats["city"] == "Goma"
    assert stats["node_count"] >= 5
    matches = graph.search("Himbi")
    assert any(n.name == "Himbi" for n in matches)
    resolved = graph.resolve_local_name("Grand marché")
    assert resolved is not None


def test_tool_registry_covers_connectors():
    platform = bootstrap_platform()
    missing = validate_connector_tool_coverage(platform.tool_registry)
    assert missing == []
    assert platform.connector_tool_count >= 30


def test_tool_execute_search_hospitals():
    registry = get_tool_registry()
    connect = get_connect_service()
    connect.connect("user_tool_test", "hospital", auth_token_ref="stub_token")
    result = registry.execute(
        "search_hospitals",
        "user_tool_test",
        {"query": "Goma"},
        connect_service=connect,
        permissions=["location", "health:read"],
    )
    assert result["connector_id"] == "hospital"
    assert result["status"] == "UNAVAILABLE"
    assert result["verified"] is False
    assert result["data"] == {"status": "NOT_EXECUTED"}


def test_tool_execute_get_balance_alias():
    registry = get_tool_registry()
    connect = get_connect_service()
    connect.connect("user_bank_test", "banking", auth_token_ref="stub_token")
    result = registry.execute(
        "get_balance",
        "user_bank_test",
        {},
        connect_service=connect,
        permissions=["banking:read"],
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["verified"] is False
    assert result["mode"] == "MOCK"
    assert result["operation"] == "read_balance"


def test_tool_send_emergency_alert_alias():
    registry = get_tool_registry()
    connect = get_connect_service()
    connect.connect("user_emergency_test", "emergency", auth_token_ref="stub_token")
    with pytest.raises(PermissionError, match="Confirmation explicite requise"):
        registry.execute(
            "send_emergency_alert",
            "user_emergency_test",
            {"incident_type": "fire", "location": "Goma"},
            connect_service=connect,
            permissions=["emergency:report"],
            confirmed=True,
        )
    result = registry.execute(
        "send_emergency_alert",
        "user_emergency_test",
        {"incident_type": "fire", "location": "Goma"},
        connect_service=connect,
        permissions=["emergency:report"],
        confirmed=True,
        confirmation_claimed=True,
    )
    assert result["status"] == "UNAVAILABLE"
    assert result["verified"] is False
    assert result["data"]["status"] == "NOT_EXECUTED"
    assert result["operation"] == "report_incident"


def test_emergency_service_catalogue_is_not_presented_as_verified():
    registry = get_connector_registry()
    result = registry.execute("emergency", "list_services", {"incident_type": "medical"})

    assert result.status.value == "PARTIAL"
    assert result.verified is False
    assert result.error_code == "MOCK_CATALOGUE_ONLY"
    services = result.data["services"]
    assert services
    assert all(service["contactable"] is False for service in services)
    assert all(service["availability"] == "mock_only" for service in services)
    assert all(service["channels"] == [] for service in services)
    assert all(service["verification_status"] == "unverified" for service in services)
    assert all(service["source"] == "development_fixture" for service in services)
    assert any("aucun numéro confirmé" in service["name"] for service in services)
