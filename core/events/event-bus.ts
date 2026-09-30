import type { EventEnvelope } from "../types/index.js";

export type EventHandler<T extends Record<string, unknown> = Record<string, unknown>> = (
  event: EventEnvelope<T>
) => void | Promise<void>;

export interface EventBus {
  publish<T extends Record<string, unknown> = Record<string, unknown>>(event: EventEnvelope<T>): Promise<void>;
  subscribe<T extends Record<string, unknown> = Record<string, unknown>>(
    eventType: string,
    handler: EventHandler<T>
  ): () => void;
  getHistory(correlationId: string): EventEnvelope[];
}

let eventCounter = 0;

function generateEventId(): string {
  eventCounter += 1;
  return `evt_${Date.now()}_${eventCounter}`;
}

export function createEventEnvelope<T extends Record<string, unknown>>(
  eventType: string,
  producer: string,
  correlationId: string,
  payload: T,
  causationId: string | null = null,
  version = 1
): EventEnvelope<T> {
  return {
    event_id: generateEventId(),
    event_type: eventType,
    version,
    timestamp: new Date().toISOString(),
    producer,
    correlation_id: correlationId,
    causation_id: causationId,
    payload: payload as T & Record<string, unknown>,
  };
}

/** Event Bus in-memory — stub fonctionnel pour Phase 0 */
export class InMemoryEventBus implements EventBus {
  private handlers = new Map<string, Set<EventHandler>>();
  private history: EventEnvelope[] = [];

  async publish<T extends Record<string, unknown>>(event: EventEnvelope<T>): Promise<void> {
    this.history.push(event as EventEnvelope);

    const typeHandlers = this.handlers.get(event.event_type);
    const wildcardHandlers = this.handlers.get("*");

    const allHandlers = [
      ...(typeHandlers ? Array.from(typeHandlers) : []),
      ...(wildcardHandlers ? Array.from(wildcardHandlers) : []),
    ];

    await Promise.all(allHandlers.map((handler) => handler(event as EventEnvelope)));
  }

  subscribe<T extends Record<string, unknown> = Record<string, unknown>>(eventType: string, handler: EventHandler<T>): () => void {
    if (!this.handlers.has(eventType)) {
      this.handlers.set(eventType, new Set());
    }
    const set = this.handlers.get(eventType)!;
    set.add(handler as EventHandler);

    return () => {
      set.delete(handler as EventHandler);
    };
  }

  getHistory(correlationId: string): EventEnvelope[] {
    return this.history.filter((e) => e.correlation_id === correlationId);
  }
}
