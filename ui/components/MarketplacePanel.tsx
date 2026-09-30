import { tessTokens } from "../tokens";
import { GlassCard } from "./GlassCard";
import { Button } from "./Button";
import { SectionTitle } from "./Badge";

export interface MarketplaceSkill {
  id: string;
  name: string;
  domain: string;
  description: string;
  status: "available" | "installed" | "planned";
}

export interface MarketplacePanelProps {
  skills?: MarketplaceSkill[];
  onInstall?: (id: string) => void;
}

const statusLabel = {
  available: "Disponible",
  installed: "Installé",
  planned: "Planifié",
};

export function MarketplacePanel({ skills = [], onInstall }: MarketplacePanelProps) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: tessTokens.spacing.md }}>
      <SectionTitle>Marketplace TESS</SectionTitle>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))",
          gap: tessTokens.spacing.sm,
        }}
      >
        {skills.map((skill) => (
          <GlassCard key={skill.id} padding="md">
            <div style={{ display: "flex", flexDirection: "column", gap: tessTokens.spacing.xs }}>
              <span
                style={{
                  fontSize: tessTokens.font.sizeXs,
                  color: tessTokens.colors.accent,
                  textTransform: "uppercase",
                  letterSpacing: "0.05em",
                }}
              >
                {skill.domain}
              </span>
              <span style={{ fontSize: tessTokens.font.sizeMd, color: tessTokens.colors.text, fontWeight: 500 }}>
                {skill.name}
              </span>
              <p style={{ margin: 0, fontSize: tessTokens.font.sizeSm, color: tessTokens.colors.textMuted, lineHeight: 1.4 }}>
                {skill.description}
              </p>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: tessTokens.spacing.xs }}>
                <span style={{ fontSize: tessTokens.font.sizeXs, color: tessTokens.colors.textMuted }}>
                  {statusLabel[skill.status]}
                </span>
                {skill.status === "available" && onInstall && (
                  <Button variant="ghost" size="sm" onClick={() => onInstall(skill.id)}>
                    Activer
                  </Button>
                )}
              </div>
            </div>
          </GlassCard>
        ))}
      </div>
    </div>
  );
}
