"""Compatibilité — délègue vers core.events.bus."""

from core.events.bus import AsyncEventBus, EventEnvelope, EventType, create_event_envelope

InMemoryEventBus = AsyncEventBus

__all__ = [
    "AsyncEventBus",
    "EventEnvelope",
    "EventType",
    "InMemoryEventBus",
    "create_event_envelope",
]
