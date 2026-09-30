import type { CSSProperties } from "react";
import { tessTokens } from "../tokens";

export interface StepIndicatorProps {
  steps: string[];
  currentStep: number;
  style?: CSSProperties;
}

export function StepIndicator({ steps, currentStep, style }: StepIndicatorProps) {
  const safeCurrent = Math.max(0, Math.min(currentStep, steps.length - 1));

  return (
    <nav aria-label="Progression" style={{ ...style }}>
      <ol
        style={{
          margin: 0,
          padding: 0,
          listStyle: "none",
          display: "flex",
          alignItems: "center",
          gap: tessTokens.spacing.xs,
        }}
      >
        {steps.map((label, index) => {
          const isDone = index < safeCurrent;
          const isActive = index === safeCurrent;
          const isPending = index > safeCurrent;

          const dotBg = isDone
            ? tessTokens.colors.success
            : isActive
              ? tessTokens.colors.accent
              : tessTokens.colors.glass;

          const dotBorder = isPending
            ? tessTokens.colors.glassBorder
            : isDone
              ? tessTokens.colors.success
              : tessTokens.colors.accent;

          return (
            <li
              key={label}
              style={{
                display: "flex",
                alignItems: "center",
                flex: index < steps.length - 1 ? 1 : undefined,
                minWidth: 0,
              }}
            >
              <div
                style={{
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: tessTokens.spacing.xs,
                  minWidth: "48px",
                }}
              >
                <span
                  aria-current={isActive ? "step" : undefined}
                  style={{
                    width: "24px",
                    height: "24px",
                    borderRadius: tessTokens.radius.full,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: tessTokens.font.sizeXs,
                    fontWeight: tessTokens.font.weight.semibold,
                    background: dotBg,
                    border: `1px solid ${dotBorder}`,
                    color: isPending ? tessTokens.colors.textMuted : "#ffffff",
                    transition: `all ${tessTokens.motion.normal}`,
                  }}
                >
                  {isDone ? "\u2713" : index + 1}
                </span>
                <span
                  style={{
                    fontSize: tessTokens.font.sizeXs,
                    color: isActive ? tessTokens.colors.text : tessTokens.colors.textMuted,
                    textAlign: "center",
                    maxWidth: "72px",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {label}
                </span>
              </div>
              {index < steps.length - 1 && (
                <span
                  aria-hidden
                  style={{
                    flex: 1,
                    height: "1px",
                    margin: `0 ${tessTokens.spacing.xs}`,
                    marginBottom: "18px",
                    background: isDone ? tessTokens.colors.success : tessTokens.colors.glassBorder,
                    transition: `background ${tessTokens.motion.normal}`,
                  }}
                />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
