"use client";

import { useState, useRef, useEffect } from "react";
import { tessTokens } from "../tokens";
import { GlassCard, glassCardStyle } from "./GlassCard";
import { Button } from "./Button";
import { Input } from "./Input";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp: string;
  streaming?: boolean;
}

export interface ChatSheetProps {
  messages?: ChatMessage[];
  onSend?: (text: string) => void;
  placeholder?: string;
}

export function ChatSheet({
  messages = [],
  onSend,
  placeholder = "Demandez quelque chose à TESS…",
}: ChatSheetProps) {
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text) return;
    onSend?.(text);
    setInput("");
  };

  return (
    <div
      style={{
        position: "fixed",
        bottom: 0,
        left: 0,
        right: 0,
        zIndex: 100,
        display: "flex",
        flexDirection: "column",
        maxHeight: "72vh",
      }}
    >
      <div
        style={{
          ...glassCardStyle("lg", "elevated"),
          borderRadius: tessTokens.radius.sheet,
          borderBottom: "none",
          flex: 1,
          display: "flex",
          flexDirection: "column",
          minHeight: "280px",
        }}
      >
        <div
          style={{
            width: "36px",
            height: "4px",
            borderRadius: "2px",
            background: tessTokens.colors.glassBorder,
            margin: "0 auto 12px",
          }}
        />

        <div
          ref={listRef}
          style={{
            flex: 1,
            overflowY: "auto",
            display: "flex",
            flexDirection: "column",
            gap: tessTokens.spacing.sm,
            marginBottom: tessTokens.spacing.md,
          }}
        >
          {messages.length === 0 && (
            <p
              style={{
                margin: 0,
                fontSize: tessTokens.font.sizeSm,
                color: tessTokens.colors.textMuted,
                textAlign: "center",
                padding: tessTokens.spacing.xl,
              }}
            >
              TESS — Territorial Emergency, Security &amp; Services
            </p>
          )}
          {messages.map((msg) => (
            <GlassCard
              key={msg.id}
              padding="sm"
              variant={msg.role === "user" ? "accent" : "default"}
              style={{
                alignSelf: msg.role === "user" ? "flex-end" : "flex-start",
                maxWidth: "85%",
              }}
            >
              <p
                style={{
                  margin: 0,
                  fontSize: tessTokens.font.sizeMd,
                  color: tessTokens.colors.text,
                  lineHeight: 1.45,
                }}
              >
                {msg.content}
              </p>
            </GlassCard>
          ))}
        </div>

        <form onSubmit={handleSubmit} style={{ display: "flex", gap: tessTokens.spacing.sm }}>
          <Input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={placeholder}
          />
          <Button type="submit" variant="primary" size="md">
            Envoyer
          </Button>
        </form>
      </div>
    </div>
  );
}
