import type {
  ConversationContext,
  ScreenContext,
  TessContext,
  TraceContext,
  UserContext,
} from "../types/index.js";

export interface ContextEngine {
  get(sessionId: string): TessContext | undefined;
  set(sessionId: string, context: TessContext): void;
  updateUser(sessionId: string, user: Partial<UserContext>): TessContext | undefined;
  updateScreen(sessionId: string, screen: Partial<ScreenContext>): TessContext | undefined;
  updateConversation(
    sessionId: string,
    conversation: Partial<ConversationContext>
  ): TessContext | undefined;
  createDefault(sessionId: string, userId: string, trace: TraceContext): TessContext;
}

export class InMemoryContextEngine implements ContextEngine {
  private contexts = new Map<string, TessContext>();

  get(sessionId: string): TessContext | undefined {
    return this.contexts.get(sessionId);
  }

  set(sessionId: string, context: TessContext): void {
    this.contexts.set(sessionId, context);
  }

  createDefault(sessionId: string, userId: string, trace: TraceContext): TessContext {
    const context: TessContext = {
      trace,
      user: {
        user_id: userId,
        session_id: sessionId,
        locale: "fr-CD",
        timezone: "Africa/Lubumbashi",
        roles: ["user"],
        permissions: [],
      },
      screen: {
        screen_id: "chat",
        active_panel: "chat-sheet",
        visible_sheets: ["chat-sheet"],
      },
      conversation: {
        conversation_id: `conv_${sessionId}`,
        message_count: 0,
      },
    };
    this.contexts.set(sessionId, context);
    return context;
  }

  updateUser(sessionId: string, user: Partial<UserContext>): TessContext | undefined {
    const ctx = this.contexts.get(sessionId);
    if (!ctx) return undefined;
    ctx.user = { ...ctx.user, ...user };
    return ctx;
  }

  updateScreen(sessionId: string, screen: Partial<ScreenContext>): TessContext | undefined {
    const ctx = this.contexts.get(sessionId);
    if (!ctx) return undefined;
    ctx.screen = { ...ctx.screen, ...screen };
    return ctx;
  }

  updateConversation(
    sessionId: string,
    conversation: Partial<ConversationContext>
  ): TessContext | undefined {
    const ctx = this.contexts.get(sessionId);
    if (!ctx) return undefined;
    ctx.conversation = { ...ctx.conversation, ...conversation };
    return ctx;
  }
}
