import type { CSSProperties, InputHTMLAttributes } from "react";
import { tessTokens } from "../tokens";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  error?: boolean;
  fullWidth?: boolean;
}

export function inputStyle(error = false): CSSProperties {
  return {
    flex: 1,
    width: "100%",
    minHeight: tessTokens.component.input.height,
    background: tessTokens.colors.bgElevated,
    border: `1px solid ${error ? tessTokens.colors.danger : tessTokens.colors.glassBorder}`,
    borderRadius: tessTokens.radius.md,
    padding: `${tessTokens.component.input.paddingY} ${tessTokens.component.input.paddingX}`,
    fontFamily: tessTokens.font.family,
    fontSize: tessTokens.font.sizeMd,
    color: tessTokens.colors.text,
    outline: "none",
    transition: `border-color ${tessTokens.motion.fast}, box-shadow ${tessTokens.motion.fast}`,
  };
}

export function Input({ error = false, fullWidth = true, style, ...props }: InputProps) {
  return (
    <input
      style={{
        ...inputStyle(error),
        width: fullWidth ? "100%" : undefined,
        flex: fullWidth ? 1 : undefined,
        ...style,
      }}
      onFocus={(e) => {
        e.currentTarget.style.borderColor = tessTokens.colors.accent;
        e.currentTarget.style.boxShadow = `0 0 0 2px ${tessTokens.colors.focusRing}`;
        props.onFocus?.(e);
      }}
      onBlur={(e) => {
        e.currentTarget.style.borderColor = error
          ? tessTokens.colors.danger
          : tessTokens.colors.glassBorder;
        e.currentTarget.style.boxShadow = "none";
        props.onBlur?.(e);
      }}
      {...props}
    />
  );
}
