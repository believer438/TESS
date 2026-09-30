import { tessTokens } from "../tokens";
import { GlassCard } from "./GlassCard";
import { SectionTitle } from "./Badge";

export interface ControlMetric {
  label: string;
  value: string | number;
  status?: "ok" | "warn" | "error";
}

export interface ControlViewProps {
  metrics?: ControlMetric[];
  activeAgents?: number;
  activeMissions?: number;
}

const statusColor = {
  ok: tessTokens.colors.success,
  warn: tessTokens.colors.warning,
  error: tessTokens.colors.danger,
};

export function ControlView({
  metrics = [],
  activeAgents = 0,
  activeMissions = 0,
}: ControlViewProps) {
  const defaultMetrics: ControlMetric[] = [
    { label: "Agents actifs", value: activeAgents, status: "ok" },
    { label: "Missions en cours", value: activeMissions, status: activeMissions > 5 ? "warn" : "ok" },
    { label: "Event Bus", value: "Opérationnel", status: "ok" },
    { label: "Policy Engine", value: "Actif", status: "ok" },
    ...metrics,
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: tessTokens.spacing.lg }}>
      <SectionTitle>Centre de contrôle</SectionTitle>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))",
          gap: tessTokens.spacing.sm,
        }}
      >
        {defaultMetrics.map((m) => (
          <GlassCard key={m.label} padding="md">
            <p style={{ margin: 0, fontSize: tessTokens.font.sizeXs, color: tessTokens.colors.textMuted }}>
              {m.label}
            </p>
            <p
              style={{
                margin: "4px 0 0",
                fontSize: tessTokens.font.sizeLg,
                fontWeight: 600,
                color: m.status ? statusColor[m.status] : tessTokens.colors.text,
              }}
            >
              {m.value}
            </p>
          </GlassCard>
        ))}
      </div>
      <GlassCard padding="md">
        <SectionTitle>Journal opérationnel</SectionTitle>
        <p style={{ margin: "8px 0 0", fontSize: tessTokens.font.sizeSm, color: tessTokens.colors.textMuted }}>
          Vue opérateur — stub Phase 0. Les événements temps réel seront branchés en Phase 1.
        </p>
      </GlassCard>
    </div>
  );
}
