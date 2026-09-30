import type { CSSProperties, MouseEvent, ReactNode } from "react";
import { tessTokens } from "../tokens";
import { glassStyle } from "../styles";

export interface GlassCardProps {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  padding?: keyof typeof tessTokens.spacing;
  variant?: "default" | "elevated" | "accent";
  interactive?: boolean;
  onClick?: () => void;
  as?: "div" | "button" | "article";
}

export function glassCardStyle(
  padding: keyof typeof tessTokens.spacing = "md",
  variant: GlassCardProps["variant"] = "default",
): CSSProperties {
  return glassStyle({
    padding,
    radius: variant === "elevated" ? "lg" : "md",
    elevated: variant === "elevated",
    accent: variant === "accent",
  });
}

/** Alias retrocompatible */
export const glassPanelStyle = glassCardStyle;

export function GlassCard({
  children,
  style,
  padding = "md",
  variant = "default",
  interactive = false,
  onClick,
  as = onClick ? "button" : "div",
}: GlassCardProps) {
  const baseStyle: CSSProperties = {
    ...glassCardStyle(padding, variant),
    transition: `background ${tessTokens.motion.normal}, border-color ${tessTokens.motion.normal}`,
    cursor: interactive || onClick ? "pointer" : undefined,
    textAlign: "left",
    width: onClick && as === "button" ? "100%" : undefined,
    ...style,
  };

  const hoverHandlers =
    interactive || onClick
      ? {
          onMouseEnter: (e: MouseEvent<HTMLElement>) => {
            e.currentTarget.style.background = tessTokens.colors.glassHover;
            e.currentTarget.style.borderColor = tessTokens.colors.glassBorderStrong;
          },
          onMouseLeave: (e: MouseEvent<HTMLElement>) => {
            const bg =
              variant === "accent"
                ? tessTokens.colors.accentSubtle
                : tessTokens.colors.glass;
            e.currentTarget.style.background = bg;
            e.currentTarget.style.borderColor =
              variant === "accent"
                ? tessTokens.colors.accentMuted
                : tessTokens.colors.glassBorder;
          },
        }
      : {};

  if (as === "button" || onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        style={{
          ...baseStyle,
          border: baseStyle.border,
          font: "inherit",
          color: "inherit",
        }}
        {...hoverHandlers}
      >
        {children}
      </button>
    );
  }

  return (
    <div style={baseStyle} {...hoverHandlers}>
      {children}
    </div>
  );
}

/** Alias retrocompatible */
export const GlassPanel = GlassCard;
