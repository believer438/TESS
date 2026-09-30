import type { CSSProperties, ReactNode } from "react";
import { tessTokens } from "../tokens";

export interface TimelineItem {
  id: string;
  title: string;
  description?: string;
  timestamp?: string;
  status?: "done" | "active" | "pending" | "error";
}

export interface TimelineProps {
  items: TimelineItem[];
  style?: CSSProperties;
}

const statusColors = {
  done: tessTokens.colors.success,
  active: tessTokens.colors.accent,
  pending: tessTokens.colors.textMuted,
  error: tessTokens.colors.danger,
};

export function Timeline({ items, style }: TimelineProps) {
  return (
    <ol
      style={{
        margin: 0,
        padding: 0,
        listStyle: "none",
        display: "flex",
        flexDirection: "column",
        gap: tessTokens.spacing.md,
        ...style,
      }}
    >
      {items.map((item, index) => {
        const status = item.status ?? (index === items.length - 1 ? "active" : "done");
        const dotColor = statusColors[status];
        const isLast = index === items.length - 1;

        return (
          <li
            key={item.id}
            style={{
              display: "grid",
              gridTemplateColumns: "16px 1fr",
              gap: tessTokens.spacing.sm,
              position: "relative",
            }}
          >
            {!isLast && (
              <span
                aria-hidden
                style={{
                  position: "absolute",
                  left: "7px",
                  top: "18px",
                  bottom: `calc(-1 * ${tessTokens.spacing.md})`,
                  width: "1px",
                  background: tessTokens.colors.glassBorder,
                }}
              />
            )}
            <span
              style={{
                width: "10px",
                height: "10px",
                marginTop: "4px",
                marginLeft: "3px",
                borderRadius: tessTokens.radius.full,
                background: status === "pending" ? "transparent" : dotColor,
                border: `2px solid ${dotColor}`,
                boxSizing: "border-box",
                zIndex: 1,
              }}
            />
            <div>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "baseline",
                  gap: tessTokens.spacing.sm,
                }}
              >
                <span
                  style={{
                    fontSize: tessTokens.font.sizeMd,
                    fontWeight: tessTokens.font.weight.medium,
                    color: tessTokens.colors.text,
                  }}
                >
                  {item.title}
                </span>
                {item.timestamp && (
                  <time
                    style={{
                      fontSize: tessTokens.font.sizeXs,
                      color: tessTokens.colors.textMuted,
                      whiteSpace: "nowrap",
                    }}
                  >
                    {item.timestamp}
                  </time>
                )}
              </div>
              {item.description && (
                <p
                  style={{
                    margin: `${tessTokens.spacing.xs} 0 0`,
                    fontSize: tessTokens.font.sizeSm,
                    color: tessTokens.colors.textMuted,
                    lineHeight: tessTokens.font.lineHeight.normal,
                  }}
                >
                  {item.description}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
