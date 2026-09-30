import { tessTokens } from "../tokens";
import { GlassCard } from "./GlassCard";
import { PriorityBadge, SectionTitle } from "./Badge";

export interface MissionItem {
  id: string;
  title: string;
  status: string;
  priority: string;
  agents: string[];
}

export interface MissionsPanelProps {
  missions?: MissionItem[];
  onSelect?: (id: string) => void;
}

export function MissionsPanel({ missions = [], onSelect }: MissionsPanelProps) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: tessTokens.spacing.md }}>
      <SectionTitle>Missions actives</SectionTitle>
      {missions.length === 0 ? (
        <p style={{ margin: 0, fontSize: tessTokens.font.sizeSm, color: tessTokens.colors.textMuted }}>
          Aucune mission en cours
        </p>
      ) : (
        missions.map((m) => (
          <GlassCard
            key={m.id}
            padding="md"
            interactive={!!onSelect}
            onClick={onSelect ? () => onSelect(m.id) : undefined}
          >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span style={{ fontSize: tessTokens.font.sizeMd, color: tessTokens.colors.text, fontWeight: 500 }}>
                  {m.title}
                </span>
                <PriorityBadge priority={m.priority} />
              </div>
              <p style={{ margin: "6px 0 0", fontSize: tessTokens.font.sizeXs, color: tessTokens.colors.textMuted }}>
                {m.status} · {m.agents.join(", ")}
              </p>
          </GlassCard>
        ))
      )}
    </div>
  );
}
