"""Connecteur e-commerce — B-Market réel optionnel, mock explicite en fallback."""

from __future__ import annotations

from typing import Any
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from connectors.base import (
    ConnectorResult,
    ConnectorStatus,
    IntegrationMode,
    Provider,
    ProviderRole,
    ResilientConnector,
)

_MOCK_PRODUCTS = [
    {"product_id": "prod_mock_001", "name": "Chaussures synthétiques", "price_minor": 499, "currency": "USD"},
    {"product_id": "prod_mock_002", "name": "Sac Goma artisanal", "price_minor": 2500, "currency": "USD"},
]


class EcommerceMockProvider(Provider):
    @property
    def provider_id(self) -> str:
        return "ecommerce_mock"

    @property
    def role(self) -> ProviderRole:
        return ProviderRole.PRIMARY

    def execute(self, operation: str, params: dict[str, Any]) -> ConnectorResult:
        if operation == "search_products":
            query = (params.get("query") or "").lower()
            products = [
                p for p in _MOCK_PRODUCTS
                if not query or query in p["name"].lower()
            ] or _MOCK_PRODUCTS
            return ConnectorResult(
                connector_id="ecommerce",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={"products": products},
                warning="synthetic fixture; no order or payment has been executed",
            )
        if operation == "get_product":
            return self._read_result(operation, {"product": _MOCK_PRODUCTS[0]})
        if operation == "get_product_offers":
            return self._read_result(operation, {"offers": [{"offer_id": "offer_mock_001", "product_id": params.get("product_id"), "price": 499, "currency": "USD", "status": "ACTIVE"}]})
        if operation == "get_buy_box":
            return self._read_result(operation, {"offer": {"offer_id": "offer_mock_001", "price": 499, "currency": "USD", "available": True}})
        if operation == "list_categories":
            return self._read_result(operation, {"categories": [{"id": "cat_mock_001", "name": "Mode"}, {"id": "cat_mock_002", "name": "Électronique"}]})
        if operation == "list_brands":
            return self._read_result(operation, {"brands": [{"id": "brand_mock_001", "name": "B-Market"}]})
        if operation == "get_cart":
            return self._read_result(operation, {"cart": {"items": [], "subtotal": 0, "currency": "USD"}})
        if operation == "preview_price":
            quantity = max(1, int(params.get("quantity", 1)))
            return self._read_result(operation, {"effective_price": 499 * quantity, "subtotal": 499 * quantity, "currency": params.get("currency", "USD"), "breakdown": []})
        if operation == "validate_coupon":
            return self._read_result(operation, {"valid": False, "reason_code": "MOCK_COUPON_NOT_CONFIGURED"})
        if operation == "get_product_rating":
            return self._read_result(operation, {"subject_type": "PRODUCT", "subject_id": params.get("product_id"), "review_count": 0, "average_rating": 0, "bayesian_score": 3.0, "wilson_score": 0, "ranking_score": 0, "confidence_minimum": 10, "distribution": {str(star): 0 for star in range(1, 6)}, "algorithm_version": "rating-v1"})
        if operation == "get_product_reviews":
            return self._read_result(operation, {"reviews": []})
        if operation == "manual_payment_options":
            return self._read_result(operation, {"options": []})
        if operation == "get_manual_payment":
            return self._read_result(operation, {"error": "MANUAL_PAYMENT_NOT_CONFIGURED"})
        if operation == "add_to_cart":
            return ConnectorResult(
                connector_id="ecommerce",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "cart_reference": "cart_mock_001",
                    "product_id": params.get("product_id"),
                    "purchase_confirmed": False,
                },
            )
        if operation == "prepare_order":
            return ConnectorResult(
                connector_id="ecommerce",
                provider_id=self.provider_id,
                provider_role=self.role,
                mode=IntegrationMode.MOCK,
                status=ConnectorStatus.SUCCESS,
                verified=True,
                operation=operation,
                data={
                    "order_reference": "order_mock_001",
                    "status": "WAITING_APPROVAL",
                    "purchase_confirmed": False,
                },
            )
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

    @staticmethod
    def _read_result(operation: str, data: dict[str, Any]) -> ConnectorResult:
        return ConnectorResult(
            connector_id="ecommerce", provider_id="ecommerce_mock", provider_role=ProviderRole.PRIMARY,
            mode=IntegrationMode.MOCK, status=ConnectorStatus.SUCCESS, verified=True,
            operation=operation, data=data,
            warning="synthetic fixture; no B-Market state was changed",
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
        return IntegrationMode.MOCK

    @property
    def description(self) -> str:
        return "Commerce en ligne — recherche produits et préparation commande (MOCK)"

    def get_providers(self) -> list[Provider]:
        return [BMarketProvider(), EcommerceMockProvider()]

    def supported_operations(self) -> list[str]:
        return ["search_products", "analyze_query", "get_recommendations", "get_product", "get_product_offers", "get_buy_box", "list_categories", "list_brands", "get_cart", "preview_price", "validate_coupon", "get_product_rating", "get_product_reviews", "manual_payment_options", "get_manual_payment", "add_to_cart", "prepare_order"]
