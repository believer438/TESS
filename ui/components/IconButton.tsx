import type { CSSProperties } from "react";
import { tessTokens } from "../tokens";

export interface IconButtonProps {
  icon: React.ReactNode;
  label: string;
  onClick?: () => void;
  active?: boolean;
  size?: number;
}

const btnStyle = (active?: boolean, size = 32): CSSProperties => ({
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  width: `${size}px`,
  height: `${size}px`,
  borderRadius: tessTokens.radius.sm,
  border: `1px solid ${active ? tessTokens.colors.accentMuted : tessTokens.colors.glassBorder}`,
  background: active ? tessTokens.colors.accentMuted : tessTokens.colors.glass,
  color: active ? tessTokens.colors.accent : tessTokens.colors.textMuted,
  cursor: "pointer",
  transition: `all ${tessTokens.motion.fast}`,
});

export function IconButton({ icon, label, onClick, active, size = 32 }: IconButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      style={btnStyle(active, size)}
    >
      {icon}
    </button>
  );
}

export { PriorityBadge, SectionTitle } from "./Badge";
