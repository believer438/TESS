"""Store in-memory — métriques et alertes pour TESS Control Dashboard."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from agents.surveillance.models import AgentHealthMetrics, MonitoringAlert, SystemComponentHealth


class AlertStore(Protocol):
    async def add_alert(self, alert: MonitoringAlert) -> None: ...

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]: ...


@dataclass
class MetricsStore:
    """Registre des métriques; les alertes peuvent être durables via un adaptateur."""

    _agent_metrics: dict[str, AgentHealthMetrics] = field(default_factory=dict)
    _system_components: dict[str, SystemComponentHealth] = field(default_factory=dict)
    _alerts: list[MonitoringAlert] = field(default_factory=list)
    _llm_requests: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=2000))
    _llm_totals: dict[str, int | float] = field(default_factory=lambda: {
        "requests": 0,
        "model_calls": 0,
        "prompt_tokens": 0,
        "reported_prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": 0.0,
        "unpriced_requests": 0,
        "fallbacks": 0,
        "errors": 0,
        "total_latency_ms": 0,
    })
    alert_store: AlertStore | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def upsert_agent_metrics(self, metrics: AgentHealthMetrics) -> None:
        async with self._lock:
            self._agent_metrics[metrics.agent_id] = metrics

    async def upsert_system_component(self, component: SystemComponentHealth) -> None:
        async with self._lock:
            self._system_components[component.name] = component

    async def add_alert(self, alert: MonitoringAlert) -> None:
        if self.alert_store is not None:
            await self.alert_store.add_alert(alert)
            return
        async with self._lock:
            self._alerts.append(alert)

    async def get_agent_metrics(self, agent_id: str) -> AgentHealthMetrics | None:
        return self._agent_metrics.get(agent_id)

    async def list_agent_metrics(self) -> list[AgentHealthMetrics]:
        return list(self._agent_metrics.values())

    async def list_system_components(self) -> list[SystemComponentHealth]:
        return list(self._system_components.values())

    async def list_alerts(self, *, limit: int = 100) -> list[MonitoringAlert]:
        if self.alert_store is not None:
            return await self.alert_store.list_alerts(limit=limit)
        return self._alerts[-limit:]

    async def list_critical_alerts(self) -> list[MonitoringAlert]:
        return [a for a in await self.list_alerts(limit=10000) if a.severity == "CRITICAL"]

    async def record_llm_request(self, observation: dict[str, Any]) -> None:
        """Record bounded, prompt-free telemetry for one API request."""
        safe = {
            key: observation.get(key)
            for key in (
                "request_id", "mission_id", "correlation_id", "user_id", "intent", "agent", "model", "provider",
                "input_tokens", "reported_input_tokens", "output_tokens", "latency_ms", "ttft_ms",
                "queue_time_ms", "tool_calls", "status", "error",
                "estimated_cost", "cost_complete", "fallback_used", "model_calls", "fast_path",
            )
            if observation.get(key) is not None
        }
        async with self._lock:
            self._llm_requests.append(safe)
            totals = self._llm_totals
            totals["requests"] += 1
            totals["model_calls"] += int(safe.get("model_calls", 0) or 0)
            totals["prompt_tokens"] += int(safe.get("input_tokens", 0) or 0)
            totals["reported_prompt_tokens"] += int(safe.get("reported_input_tokens", 0) or 0)
            totals["completion_tokens"] += int(safe.get("output_tokens", 0) or 0)
            totals["total_latency_ms"] += int(safe.get("latency_ms", 0) or 0)
            totals["fallbacks"] += int(bool(safe.get("fallback_used", False)))
            totals["errors"] += int(safe.get("status") == "error")
            totals["unpriced_requests"] += int(
                bool(safe.get("model_calls")) and not safe.get("cost_complete", False)
            )
            if safe.get("estimated_cost") is not None:
                totals["cost_usd"] += float(safe["estimated_cost"])

    async def llm_summary(self, *, recent_limit: int = 50) -> dict[str, Any]:
        async with self._lock:
            totals = dict(self._llm_totals)
            requests = int(totals["requests"])
            return {
                **totals,
                "average_latency_ms": round(
                    int(totals["total_latency_ms"]) / requests, 2
                ) if requests else 0.0,
                "recent": list(self._llm_requests)[-max(1, min(recent_limit, 200)):],
            }

    async def summary(self) -> dict[str, Any]:
        agents = list(self._agent_metrics.values())
        alerts = await self.list_alerts(limit=10000)
        return {
            "agents_total": len(agents),
            "agents_online": sum(1 for a in agents if a.status == "ONLINE"),
            "agents_degraded": sum(1 for a in agents if a.status == "DEGRADED"),
            "agents_offline": sum(1 for a in agents if a.status == "OFFLINE"),
            "alerts_total": len(alerts),
            "alerts_critical": len([a for a in alerts if a.severity == "CRITICAL"]),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "llm": await self.llm_summary(recent_limit=20),
        }
