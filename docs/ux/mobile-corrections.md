# Corrections UX — tess-mobile

> Audit : `node tools/ux-audit.mjs --app=mobile` — **score estimé 59/100 (auto) / 62/100 (manuel Phase 0)**

## Synthèse

Le mobile a le socle le plus complet (TESS Sheet, streaming, missions, haptics) mais souffre de **tokens dupliqués**, de **typographie 9 px illisible**, de **touch targets 32 px** et d'une **double surface chat** (écran principal + sheet).

---

## Corrections prioritaires

### P0 — Bloquant accessibilité

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 1 | `IconButton` défaut **32×32 px** (< 44 px WCAG) | `src/components/IconButton.tsx` | `size = 44` ou `hitSlop` 6 px ; nav header utiliser `size={44}` |
| 2 | **fontSize: 9** (10 occurrences) | `ChatBubble`, `MissionTimeline`, `StatusBadge`, `VoiceButton`, `MissionsPanel`, `features/chat/*` | Remplacer par `tessTokens.font.sizeXs` (11 px) |
| 3 | Nav header **5 icônes** en 180 px max | `ChatScreen.tsx` L134–160 | Bottom tab bar dédiée ou menu « Plus » ; éviter wrap sur iPhone SE |

### P1 — Cohérence design system

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 4 | Tokens **dupliqués** — mobile n'utilise pas `@tess/ui` | `src/theme/tokens.ts` vs `ui/tokens.native.ts` | Importer `tessTokens` depuis `@tess/ui` ; supprimer copie locale |
| 5 | Couleurs **hardcodées** | `ChatScreen.tsx`, `RootNavigator.tsx`, `TessButton.tsx`, `VoiceButton.tsx` | `#0a0a0c` → `tessTokens.colors.bg` ; `#fff` → token `text` ou constante `onAccent` |
| 6 | **Double chat** — messages + input dans `ChatScreen` ET `TessSheet` | `ChatScreen.tsx`, `TessSheet.tsx` | Phase 1 : sheet = mode compact uniquement ; masquer input bar principal quand sheet > collapsed |

### P2 — Expérience produit

| # | Problème | Fichier(s) | Action |
|---|----------|------------|--------|
| 7 | `paddingBottom: 100` fixe input bar | `ChatScreen.tsx` L296 | Calcul dynamique : hauteur sheet collapsed (12 %) + safe-area |
| 8 | `VoiceButton` sheet **52 px** mais header nav **40 px** | `TessSheet.tsx`, `VoiceButton.tsx` | Uniformiser à 44 px minimum partout |
| 9 | Dossier **`features/chat/`** parallèle à `components/` | `src/features/chat/` | Fusionner ou archiver — éviter deux `ChatBubble` divergents |
| 10 | Pas de **StreamingIndicator** global connexion | `ChatScreen.tsx` | Afficher badge « flux » quand `wsConnected` + message streaming actif |

---

## Détail par critère framework

### Clarté chat — 72 %
- ✅ Bulles role-based, label TESS, timestamps
- ⚠️ Tag « flux » en 9 px
- ❌ Duplication sheet/écran prête à confondre l'utilisateur

### Sheet control — 78 %
- ✅ Snap 12/52/88 %, blur glass, wake bar, backdrop
- ⚠️ Chevauchement input bar (100 px padding)
- ❌ Voix dupliquée (input bar + sheet)

### Streaming — 85 %
- ✅ `StreamingText` avec animation
- ⚠️ Pas de désactivation envoi explicite pendant stream

### Mission tracking — 80 %
- ✅ `MissionsPanel`, timeline, priorités, skeleton
- ⚠️ Détail mission via mocks statiques

### Touch targets — 45 %
- ❌ IconButton 32 px par défaut
- ⚠️ Bouton retour mission ~12 px icône sans zone étendue

### Contraste — 70 %
- ✅ Palette tokens cohérente
- ⚠️ 7 hex hardcodés

### Hiérarchie — 65 %
- ✅ Échelle tokens respectée sauf 9 px
- ⚠️ Brand 18 px OK ; metadata trop petite

---

## Scorecard rempli (Phase 0)

| Critère | Poids | Score % | Points |
|---------|-------|---------|--------|
| Clarté chat | 15 | 72 | 10.8 |
| Sheet control | 15 | 78 | 11.7 |
| Streaming | 10 | 85 | 8.5 |
| Mission tracking | 15 | 80 | 12.0 |
| Touch targets | 15 | 45 | 6.8 |
| Contraste | 15 | 70 | 10.5 |
| Hiérarchie | 15 | 65 | 9.8 |
| **TOTAL** | **100** | | **62/100** |

---

## Ordre d'implémentation recommandé

1. `IconButton` 44 px + font 9 → 11 px (1 PR)
2. Unification tokens `@tess/ui` (1 PR)
3. Clarifier chat vs sheet — UX single input (1 PR design + 1 PR code)
4. Nav mobile bottom tabs (1 PR)
