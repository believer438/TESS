"""Équipe Surveillance & Monitoring — style Google SRE."""

from __future__ import annotations

from agents.surveillance.health_monitor_agent import HealthMonitorAgent
from agents.surveillance.mission_monitor_agent import MissionMonitorAgent
from agents.surveillance.orchestrator import SurveillanceOrchestrator, create_surveillance_stack
from agents.surveillance.security_monitor_agent import SecurityMonitorAgent
from agents.surveillance.system_monitor_agent import SystemMonitorAgent
from agents.surveillance.watchdog_agent import WatchdogAgent

SURVEILLANCE_AGENTS = [
    "health-monitor-agent",
    "system-monitor-agent",
    "mission-monitor-agent",
    "security-monitor-agent",
    "watchdog-agent",
    "surveillance-orchestrator",
]

__all__ = [
    "HealthMonitorAgent",
    "MissionMonitorAgent",
    "SecurityMonitorAgent",
    "SurveillanceOrchestrator",
    "SystemMonitorAgent",
    "WatchdogAgent",
    "SURVEILLANCE_AGENTS",
    "create_surveillance_stack",
]
