import type { CSSProperties, ReactNode } from "react";
import { tessTokens, type Priority } from "../tokens";

export type BadgeVariant = "default" | "accent" | "success" | "warning" | "danger" | "priority";

export interface BadgeProps {
  children: ReactNode;
  variant?: BadgeVariant;
  priority?: Priority;
  style?: CSSProperties;
}

const variantColors: Record<Exclude<BadgeVariant, "priority">, { color: string; bg: string; border: string }> = {
  default: {
    color: tessTokens.colors.textMuted,
    bg: tessTokens.colors.glass,
    border: tessTokens.colors.glassBorder,
  },
  accent: {
    color: tessTokens.colors.accent,
    bg: tessTokens.colors.accentMuted,
    border: tessTokens.colors.accentMuted,
  },
  success: {
    color: tessTokens.colors.success,
    bg: tessTokens.colors.successMuted,
    border: tessTokens.colors.successMuted,
  },
  warning: {
    color: tessTokens.colors.warning,
    bg: tessTokens.colors.warningMuted,
    border: tessTokens.colors.warningMuted,
  },
  danger: {
    color: tessTokens.colors.danger,
    bg: tessTokens.colors.dangerMuted,
    border: tessTokens.colors.dangerMuted,
  },
};

export function badgeStyle(variant: BadgeVariant = "default", priority?: Priority): CSSProperties {
  const palette =
    variant === "priority" && priority
      ? {
          color: tessTokens.colors.priority[priority],
          bg: "transparent",
          border: tessTokens.colors.priority[priority],
        }
      : variantColors[variant === "priority" ? "default" : variant];

  return {
    display: "inline-flex",
    alignItems: "center",
    fontSize: tessTokens.font.sizeXs,
    fontWeight: tessTokens.font.weight.semibold,
    letterSpacing: "0.04em",
    color: palette.color,
    background: palette.bg,
    padding: "2px 6px",
    borderRadius: tessTokens.radius.sm,
    border: `1px solid ${palette.border}`,
    lineHeight: tessTokens.font.lineHeight.tight,
  };
}

export function Badge({ children, variant = "default", priority, style }: BadgeProps) {
  return (
    <span style={{ ...badgeStyle(variant, priority), ...style }}>
      {children}
    </span>
  );
}

export function PriorityBadge({ priority }: { priority: string }) {
  const p = priority as Priority;
  const isKnown = p in tessTokens.colors.priority;

  return (
    <Badge variant="priority" priority={isKnown ? p : undefined} style={!isKnown ? { opacity: 0.9 } : undefined}>
      {priority}
    </Badge>
  );
}

export function SectionTitle({ children }: { children: ReactNode }) {
  return (
    <h2
      style={{
        margin: 0,
        fontSize: tessTokens.font.sizeSm,
        fontWeight: tessTokens.font.weight.semibold,
        letterSpacing: "0.06em",
        textTransform: "uppercase",
        color: tessTokens.colors.textMuted,
      }}
    >
      {children}
    </h2>
  );
}
