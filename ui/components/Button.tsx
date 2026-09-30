import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from "react";
import { tessTokens } from "../tokens";

export type ButtonVariant = "primary" | "ghost" | "danger" | "subtle";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  children: ReactNode;
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  fullWidth?: boolean;
}

const sizeStyles: Record<ButtonSize, CSSProperties> = {
  sm: {
    minHeight: tessTokens.component.button.heightSm,
    padding: `6px ${tessTokens.component.button.paddingXSm}`,
    fontSize: tessTokens.font.sizeXs,
    borderRadius: tessTokens.radius.sm,
  },
  md: {
    minHeight: tessTokens.component.button.heightMd,
    padding: `10px ${tessTokens.component.button.paddingXMd}`,
    fontSize: tessTokens.font.sizeSm,
    borderRadius: tessTokens.radius.md,
  },
  lg: {
    minHeight: tessTokens.component.button.heightLg,
    padding: `12px ${tessTokens.component.button.paddingXLg}`,
    fontSize: tessTokens.font.sizeMd,
    borderRadius: tessTokens.radius.md,
  },
};

const variantStyles: Record<ButtonVariant, CSSProperties> = {
  primary: {
    background: tessTokens.colors.accent,
    border: "none",
    color: "#ffffff",
  },
  ghost: {
    background: "transparent",
    border: `1px solid ${tessTokens.colors.accent}`,
    color: tessTokens.colors.accent,
  },
  danger: {
    background: tessTokens.colors.danger,
    border: "none",
    color: "#ffffff",
  },
  subtle: {
    background: tessTokens.colors.glass,
    border: `1px solid ${tessTokens.colors.glassBorder}`,
    color: tessTokens.colors.text,
  },
};

export function buttonStyle(variant: ButtonVariant = "primary", size: ButtonSize = "md"): CSSProperties {
  return {
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    gap: tessTokens.spacing.xs,
    fontFamily: tessTokens.font.family,
    fontWeight: tessTokens.font.weight.semibold,
    cursor: "pointer",
    transition: `opacity ${tessTokens.motion.fast}, background ${tessTokens.motion.fast}`,
    ...sizeStyles[size],
    ...variantStyles[variant],
  };
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  loading = false,
  fullWidth = false,
  disabled,
  type = "button",
  style,
  ...props
}: ButtonProps) {
  const isDisabled = disabled || loading;

  return (
    <button
      type={type}
      disabled={isDisabled}
      style={{
        ...buttonStyle(variant, size),
        width: fullWidth ? "100%" : undefined,
        opacity: isDisabled ? 0.45 : 1,
        cursor: isDisabled ? "not-allowed" : "pointer",
        ...style,
      }}
      {...props}
    >
      {loading ? "..." : children}
    </button>
  );
}
