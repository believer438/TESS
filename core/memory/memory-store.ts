export interface MemoryEntry {
  key: string;
  value: unknown;
  scope: "session" | "user" | "mission" | "global";
  scope_id: string;
  created_at: string;
  expires_at?: string;
}

export interface MemoryStore {
  set(entry: Omit<MemoryEntry, "created_at">): MemoryEntry;
  get(key: string, scope: MemoryEntry["scope"], scopeId: string): unknown | undefined;
  list(scope: MemoryEntry["scope"], scopeId: string): MemoryEntry[];
  delete(key: string, scope: MemoryEntry["scope"], scopeId: string): boolean;
}

export class InMemoryMemoryStore implements MemoryStore {
  private store = new Map<string, MemoryEntry>();

  private key(scope: MemoryEntry["scope"], scopeId: string, key: string): string {
    return `${scope}:${scopeId}:${key}`;
  }

  set(entry: Omit<MemoryEntry, "created_at">): MemoryEntry {
    const full: MemoryEntry = { ...entry, created_at: new Date().toISOString() };
    this.store.set(this.key(entry.scope, entry.scope_id, entry.key), full);
    return full;
  }

  get(key: string, scope: MemoryEntry["scope"], scopeId: string): unknown | undefined {
    const entry = this.store.get(this.key(scope, scopeId, key));
    if (!entry) return undefined;
    if (entry.expires_at && new Date(entry.expires_at) < new Date()) {
      this.delete(key, scope, scopeId);
      return undefined;
    }
    return entry.value;
  }

  list(scope: MemoryEntry["scope"], scopeId: string): MemoryEntry[] {
    const prefix = `${scope}:${scopeId}:`;
    return Array.from(this.store.values()).filter((e) =>
      this.key(e.scope, e.scope_id, e.key).startsWith(prefix)
    );
  }

  delete(key: string, scope: MemoryEntry["scope"], scopeId: string): boolean {
    return this.store.delete(this.key(scope, scopeId, key));
  }
}
