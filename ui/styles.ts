import type { CSSProperties } from "react";
import { tessTokens } from "./tokens";

export type SpacingKey = keyof typeof tessTokens.spacing;
export type RadiusKey = keyof typeof tessTokens.radius;

export function glassStyle(options?: {
  padding?: SpacingKey;
  radius?: RadiusKey;
  elevated?: boolean;
  accent?: boolean;
}): CSSProperties {
  const { padding = "md", radius = "md", elevated = false, accent = false } = options ?? {};

  return {
    background: accent ? tessTokens.colors.accentSubtle : tessTokens.colors.glass,
    backdropFilter: elevated ? tessTokens.glass.backdropStrong : tessTokens.glass.backdrop,
    WebkitBackdropFilter: elevated ? tessTokens.glass.backdropStrong : tessTokens.glass.backdrop,
    border: `1px solid ${accent ? tessTokens.colors.accentMuted : tessTokens.colors.glassBorder}`,
    borderRadius: tessTokens.radius[radius],
    boxShadow: elevated
      ? `${tessTokens.glass.shadowElevated}, ${tessTokens.glass.highlight}`
      : `${tessTokens.glass.shadow}, ${tessTokens.glass.highlight}`,
    padding: tessTokens.spacing[padding],
  };
}

export function focusRingStyle(): CSSProperties {
  return {
    outline: "none",
    boxShadow: `0 0 0 2px ${tessTokens.colors.focusRing}`,
  };
}
