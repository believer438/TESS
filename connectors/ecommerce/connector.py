"""Connecteur e-commerce — B-Market optionnel, sans catalogue mock présenté comme réel."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from connectors.base import (
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    Provider,
    ProviderRole,
    ResilientConnector,
)

_SUPPORTED_OPERATIONS = {
    "search_products", "analyze_query", "get_recommendations", "get_product",
    "get_product_offers", "get_buy_box", "list_categories", "list_brands",
    "get_cart", "preview_price", "validate_coupon", "get_product_rating",
    "get_product_reviews", "manual_payment_options", "get_manual_payment",
    "add_to_cart", "prepare_order",
}


class EcommerceMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "ecommerce_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.FALLBACK

    @property
    def available(self) -> bool:
        # Preserve the real provider's failure reason when it is configured;
        # mock data must never hide an API timeout or rejection.
        return not bool(os.getenv("TESS_CONNECTOR_ECOMMERCE_API_URL"))

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation not in _SUPPORTED_OPERATIONS:
            return ConnectorResult(
                connector_id="ecommerce",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.FAILED,
                verified=False,
                operation=operation,
                error_code="UNSUPPORTED_OPERATION",
            )
        return ConnectorResult(
            connector_id="ecommerce",
            provider_id=self.provider_id,
            provider_role=self.role,
            mode=IntegrationMode.MOCK,
            status=ConnectorStatus.UNAVAILABLE,
            verified=False,
            operation=operation,
            data={"status": "NOT_EXECUTED"},
            error_code="BMARKET_PROVIDER_NOT_CONFIGURED",
            warning="Aucune donnée produit ni opération de commande n'a été simulée.",
        )


class BMarketProvider(Provider):
    """Adaptateur HTTP allowlisté vers les APIs B-Market."""

    @property
    def provider_id(self) -> str:
        return "bmarket_api"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    @property
    def available(self) -> bool:
        return bool(os.getenv("TESS_CONNECTOR_ECOMMERCE_API_URL"))

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        routes = {
            "analyze_query": ("POST", "/api/v1/query-intelligence/analyze"),
            "get_recommendations": ("GET", "/api/v1/recommendations/v2/homepage"),
            "get_product": ("GET", "/api/v1/catalog/products/{product_id}"),
            "get_product_offers": ("GET", "/api/v1/products/{product_id}/offers"),
            "get_buy_box": ("GET", "/api/v1/products/{product_id}/buy-box"),
            "list_categories": ("GET", "/api/v1/categories"),
            "list_brands": ("GET", "/api/v1/brands"),
            "get_cart": ("GET", "/api/v1/carts/current"),
            "preview_price": ("POST", "/api/v1/pricing/preview"),
            "validate_coupon": ("POST", "/api/v1/pricing/coupons/validate"),
            "get_product_rating": ("GET", "/api/v1/ratings/products/{product_id}"),
            "get_product_reviews": ("GET", "/api/v1/ratings/products/{product_id}/reviews"),
            "manual_payment_options": ("GET", "/api/v1/payments/manual/options"),
            "get_manual_payment": ("GET", "/api/v1/payments/manual/{submission_id}"),
        }
        if operation == "search_products":
            method, path = "POST", "/api/v1/ai/search"
        elif operation in routes:
            method, path = routes[operation]
        else:
            return ConnectorResult(
                connector_id="ecommerce", provider_id=self.provider_id, provider_role=self.role,
                mode=IntegrationMode.PRODUCTION, status=ConnectorStatus.FAILED, verified=False,
                operation=operation, error_code="UNSUPPORTED_OPERATION",
            )
        base_url = os.environ["TESS_CONNECTOR_ECOMMERCE_API_URL"].rstrip("/")
        path = path.format(product_id=str(params.get("product_id", "")), submission_id=str(params.get("submission_id", "")))
        payload_data = {key: value for key, value in params.items() if not key.startswith("_")}
        if operation == "search_products":
            payload_data = {"query": str(params.get("query", "")), "limit": min(int(params.get("limit", 20)), 50)}
        elif operation == "analyze_query":
            payload_data = {"query": str(params.get("query", ""))}
        elif operation == "get_recommendations":
            path = f"{path}?limit={min(max(int(params.get('limit', 20)), 1), 100)}"
        elif operation == "manual_payment_options":
            path = f"{path}?currency={str(params.get('currency', 'CDF')).upper()}"
        payload = json.dumps(payload_data).encode()
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        token = os.getenv("TESS_CONNECTOR_ECOMMERCE_API_KEY")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if params.get("_authorization"):
            headers["Authorization"] = str(params["_authorization"])
        try:
            request = Request(f"{base_url}{path}", data=payload if method == "POST" else None, headers=headers, method=method)
            with urlopen(request, timeout=5) as response:  # noqa: S310 — URL is operator configuration
                data = json.loads(response.read().decode("utf-8"))
            return ConnectorResult(
                connector_id="ecommerce", provider_id=self.provider_id, provider_role=self.role,
                mode=IntegrationMode.PRODUCTION, status=ConnectorStatus.SUCCESS, verified=True,
                operation=operation,
                data=(data if operation != "search_products" else {"products": data.get("results", [])}),
            )
        except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
            return ConnectorResult(
                connector_id="ecommerce", provider_id=self.provider_id, provider_role=self.role,
                mode=IntegrationMode.PRODUCTION, status=ConnectorStatus.UNAVAILABLE, verified=False,
                operation=operation, error_code="BMARKET_API_UNAVAILABLE", data={"message": str(exc)},
            )


class EcommerceConnector(ResilientConnector):
    @property
    def connector_id(self) -> str:
        return "ecommerce"

    @property
    def mode(self) -> IntegrationMode:
        return (
            IntegrationMode.PRODUCTION
            if BMarketProvider().available
            else IntegrationMode.MOCK
        )

    @property
    def description(self) -> str:
        mode = self.mode.value
        return f"Commerce B-Market — connecteur en mode {mode}"

    def get_providers(self) -> list[Provider]:
        return [BMarketProvider(), EcommerceMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_products", "analyze_query", "get_recommendations", "get_product", "get_product_offers", "get_buy_box", "list_categories", "list_brands", "get_cart", "preview_price", "validate_coupon", "get_product_rating", "get_product_reviews", "manual_payment_options", "get_manual_payment", "add_to_cart", "prepare_order"]
