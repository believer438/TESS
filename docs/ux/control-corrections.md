# Corrections UX — tess-control

> Audit : `node tools/ux-audit.mjs --app=control` — **score estimé 55/100 (auto) / 58/100 (manuel Phase 0)**

## Synthèse

`tess-control` a évolué vers un **ControlCenter** complet (grille agents/carte/alertes/event wall) — bien au-delà du stub `ControlView` initial. Les problèmes majeurs : **emojis de sévérité** (contradiction vision UI sobre), **touch targets 28 px**, **typo 9–10 px**, et absence de **stylesheet tokens** dédié (styles inline).

---

## Corrections prioritaires

### P0 — Vision UI / sobriété

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 1 | **Emojis sévérité** 🔴🟠🟡 | `features/monitoring/utils.ts` L14–22 | Remplacer par pastilles CSS (`severity-dot--critical`) ou Lucide `Circle` coloré |
| 2 | Caractère **✓** statut agent | `AgentsStatusPanel.tsx` L110 | Lucide `Check` / `X` / `AlertTriangle` selon statut |
| 3 | Bouton refresh **28×28 px** | `ControlCenter.tsx` L80–81 | Minimum 44 px (`tessTokens.component.button.heightMd`) |

### P1 — Design system

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 4 | Pas de **`globals.css`** tokens (app Vite) | `src/` | Créer `src/styles/control.css` avec variables `--tess-*` importées depuis spec web |
| 5 | Styles **100 % inline** | Tous composants monitoring | Extraire classes `.control-grid`, `.control-panel`, `.event-row` |
| 6 | `#0a0a0c` hardcodé | `ApprovalQueue.tsx` L92 | `tessTokens.colors.bg` |
| 7 | **fontSize 9 px** | `AgentsStatusPanel`, `MapStubPanel` | → `tessTokens.font.sizeXs` (11 px) |
| 8 | **fontSize 10 px** timestamp | `ControlCenter.tsx` L68 | → `sizeXs` |

### P2 — Opérateur / mission tracking

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 9 | Event wall sans **filtre priorité** | `EventWall.tsx` | Tabs P0–P4 + compteur critical (déjà partiel dans header) |
| 10 | Grille 3 col **non responsive** | `ControlCenter.tsx` L114 | `@media (max-width: 1023px) { grid-template-columns: 1fr; }` stack vertical tablet |

---

## Détail par critère framework

*(Critères chat/sheet : N/A — poids redistribué)*

### Streaming / temps réel — 55 %
- ✅ `useEventFeed`, `EventWall`, refresh manuel
- ⚠️ Pas de WebSocket live Phase 0
- ❌ Pas d'indicateur pulse sur nouvelles alertes

### Mission tracking — 60 %
- ✅ `MissionTable`, `MissionDetailPanel`, `WorkflowGraph`
- ⚠️ Lien mission ↔ chat utilisateur absent
- ⚠️ Approval queue stub

### Touch targets — 50 %
- ❌ Refresh 28 px
- ⚠️ Lignes event wall cliquables sans min-height

### Contraste — 75 %
- ✅ Usage majoritaire `@tess/ui` tokens
- ❌ Emojis couleur ≠ tokens accessibles

### Hiérarchie — 62 %
- ✅ Titres `sizeLg`, sections claires
- ⚠️ Densité élevée event wall sans grouping temporel

---

## Scorecard rempli (Phase 0)

| Critère | Poids | Score % | Points | Notes |
|---------|-------|---------|--------|-------|
| Clarté chat | — | N/A | — | Pas de chat |
| Sheet control | — | N/A | — | N/A |
| Streaming / temps réel | 25 | 55 | 13.8 | Redistrib. |
| Mission tracking | 25 | 60 | 15.0 | Redistrib. |
| Touch targets | 15 | 50 | 7.5 | |
| Contraste | 15 | 75 | 11.3 | |
| Hiérarchie | 20 | 62 | 12.4 | Redistrib. |
| **TOTAL** | **100** | | **58/100** | |

---

## Remplacement emojis — spec

```tsx
// utils.ts — remplacer severityEmoji par :
export function severityDotStyle(severity: MonitorSeverity): CSSProperties {
  return {
    width: 8,
    height: 8,
    borderRadius: "50%",
    background: severityColor(severity),
    boxShadow: severity === "CRITICAL" ? `0 0 6px ${tessTokens.colors.danger}` : undefined,
  };
}
```

Conforme à la règle attached_assets : **icônes Lucide, pas d'emoji décoratif**.

---

## Ordre d'implémentation recommandé

1. Supprimer emojis + icônes Lucide (1 PR)
2. Touch targets header (1 PR)
3. `control.css` + extraction styles (1 PR)
4. Responsive grille tablet (1 PR)
