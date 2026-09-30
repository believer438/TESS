# Corrections UX — tess-web

> Audit : `node tools/ux-audit.mjs --app=web` — **score estimé 91/100 (auto) / 71/100 (manuel Phase 0)**

## Synthèse

Le web a la **meilleure base CSS** (`globals.css` complet, touch-target 44 px, TessSheet responsive). Les écarts concernent surtout le **streaming non branché au chat**, un **bug CSS media queries**, et des **couleurs inline** sporadiques.

---

## Corrections prioritaires

### P0 — Bug layout

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 1 | **Media queries mal fermées** — règles mobile nav (L599–634) hors bloc `@media` | `src/app/globals.css` | Encapsuler `.app-nav-top`, `.app-nav-bottom`, `.chat-layout` dans `@media (max-width: 767px) { }` |
| 2 | Input desktop **masqué** (`display: none`) dans `ChatView` | `ChatView.tsx` L118–133 | Sur desktop ≥768 px, afficher barre fixe ; sheet = panneau latéral sans input dupliqué |

### P1 — Parité mobile/web

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 3 | **Pas de streaming** dans bulles chat web | `ChatView.tsx`, `TessSheet.tsx` | Réutiliser `StreamingIndicator` + état `streaming` sur messages mock/API |
| 4 | Bulles chat **sans label TESS** ni timestamp | `globals.css` `.chat-bubble`, `TessSheet.tsx` | Aligner sur mobile : header role, heure, tag flux |
| 5 | Couleur accent **hardcodée** | `missions/[id]/page.tsx` L18 | `color={tessTokens.colors.accent}` |
| 6 | `#fff` inline | `ConnectedServicesPanel.tsx` L135 | `tessTokens.colors.text` ou classe `.tess-btn-primary` |

### P2 — Polish

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 7 | Nav bottom label **10 px** | `globals.css` L179 | `--tess-font-xs` (11 px) minimum |
| 8 | `themeColor` hardcodé | `layout.tsx` L14 | Constante depuis tokens |
| 9 | Mission viewer sans **lien retour chat** | `MissionViewer.tsx` | CTA « Discuter avec TESS » → `/` avec contexte mission |
| 10 | Pas de **focus visible** sur `.tess-input` | `globals.css` | Ajouter `:focus-visible { box-shadow: 0 0 0 2px var(--tess-accent-muted); }` |

---

## Détail par critère framework

### Clarté chat — 68 %
- ✅ Layout responsive, empty state, status health
- ⚠️ Bulles simplifiées vs mobile (pas de label/timestamp)
- ❌ Streaming absent dans le flux principal

### Sheet control — 82 %
- ✅ Snap CSS, sidebar desktop/tablet, wake bar
- ⚠️ Messages cachés en mode collapsed (OK) mais pas de streaming visuel
- ⚠️ Bug media query peut casser nav mobile

### Streaming — 40 %
- ✅ Composant `StreamingIndicator` existe
- ❌ Non utilisé dans `ChatView` / `TessSheet`

### Mission tracking — 75 %
- ✅ `MissionViewer`, priorités, pages dédiées
- ⚠️ Pas de flux temps réel Phase 0

### Touch targets — 88 %
- ✅ `.touch-target`, `--touch-min: 44px`, bottom nav
- ⚠️ Labels nav 10 px (lisibilité, pas touch)

### Contraste — 85 %
- ✅ Variables CSS alignées `ui/tokens.ts`
- ⚠️ 3 hex inline restants

### Hiérarchie — 82 %
- ✅ Échelle typographique respectée
- ✅ Glass cards, section titles

---

## Scorecard rempli (Phase 0)

| Critère | Poids | Score % | Points |
|---------|-------|---------|--------|
| Clarté chat | 15 | 68 | 10.2 |
| Sheet control | 15 | 82 | 12.3 |
| Streaming | 10 | 40 | 4.0 |
| Mission tracking | 15 | 75 | 11.3 |
| Touch targets | 15 | 88 | 13.2 |
| Contraste | 15 | 85 | 12.8 |
| Hiérarchie | 15 | 82 | 12.3 |
| **TOTAL** | **100** | | **71/100** |

---

## Patch CSS suggéré (media queries)

```css
@media (max-width: 767px) {
  .app-nav-top {
    display: none;
  }
  .app-nav-bottom {
    display: block;
  }
  /* … reste des règles mobile … */
}
```

Actuellement les règles L599–634 s'appliquent **à toutes les tailles d'écran**, masquant la nav desktop.

---

## Ordre d'implémentation recommandé

1. Fix media queries `globals.css` (urgent)
2. Brancher streaming + enrichir bulles chat
3. Input desktop vs sheet — comportement par breakpoint
4. Nettoyage hex inline
