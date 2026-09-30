# Framework d'évaluation UX — TESS (Agent UX 2)

> Référence vision UI : `attached_assets/` — TESS comme **plateforme d'intelligence opérationnelle**, pas un chatbot. Le **TESS Sheet** (« Hey TESS », « Que puis-je faire ? ») est la couche d'interaction rapide ; le chat principal reste la surface de travail ; les missions sont le fil conducteur de confiance.

## Périmètre

| App | Rôle | Utilisateurs cibles |
|-----|------|---------------------|
| **tess-mobile** | Interface utilisateur terrain | Citoyens, opérateurs mobiles |
| **tess-web** | Interface web responsive | Administrateurs, opérateurs, pros |
| **tess-control** | Centre de contrôle opérateur | Équipe plateforme, supervision |

Package partagé : `@tess/ui` (`ui/tokens.ts`, `ui/tokens.native.ts`).

---

## Critères d'évaluation (100 points)

Chaque critère est noté **0–100 %** puis pondéré. La note finale est sur **/100**.

### 1. Clarté du chat (15 pts)

**Objectif :** l'utilisateur comprend immédiatement qui parle, l'état de la conversation et la prochaine action.

| Niveau | Description |
|--------|-------------|
| **Excellent (90–100 %)** | Bulles distinctes user/assistant/system ; label « TESS » ; horodatage ; état vide explicite ; pas de jargon interne visible |
| **Acceptable (60–89 %)** | Rôles visibles mais timestamps ou états manquants sur certains messages |
| **Insuffisant (<60 %)** | Messages indistinguables, pas de feedback d'envoi, contenu technique brut |

**Checklist :**
- [ ] Distinction visuelle user / assistant / system
- [ ] Placeholder et empty state orientés action (« Demandez quelque chose à TESS… »)
- [ ] Indicateur connexion (health, WebSocket)
- [ ] Pas d'emoji décoratif — icônes Lucide uniquement (vision sobre)
- [ ] Langue cohérente (fr-FR)

---

### 2. Sheet control — TESS Sheet (15 pts)

**Objectif :** couche d'interaction rapide conforme à la spec : collapsed 12 %, half 52 %, full 88 % ; wake « TESS » + micro.

| Niveau | Description |
|--------|-------------|
| **Excellent** | 3 snap points ; drag/handle ; backdrop ; wake bar ; input toujours accessible ; safe-area |
| **Acceptable** | Snap points OK mais chevauchement clavier/nav ou duplication chat |
| **Insuffisant** | Sheet absente, non draggable, ou confondue avec le chat principal |

**Checklist :**
- [ ] Snap points 12 / 52 / 88 % (mobile) ou équivalent sidebar (desktop web)
- [ ] Bouton wake « TESS » + sous-titre contextuel
- [ ] Voix accessible depuis le sheet (Phase 0+)
- [ ] Pas de double saisie confuse (chat plein écran + sheet)
- [ ] Glass / liquid glass cohérent avec tokens

---

### 3. Streaming (10 pts)

**Objectif :** l'utilisateur perçoit que TESS « réfléchit » et que la réponse arrive progressivement.

| Niveau | Description |
|--------|-------------|
| **Excellent** | Texte streamé mot à mot ; tag « flux » ; curseur/animation ; désactivation envoi pendant stream |
| **Acceptable** | Indicateur statique « en cours » sans animation fine |
| **Insuffisant** | Réponse apparaît d'un bloc sans feedback |

**Checklist :**
- [ ] `StreamingText` (mobile) ou `StreamingIndicator` (web)
- [ ] État `streaming` sur les messages assistant
- [ ] Pas de clignotement agressif (respect `motion.normal` ~180 ms)

---

### 4. Mission tracking (15 pts)

**Objectif :** rendre visible le cycle **plan → agents → exécution → vérification** (vision attached_assets).

| Niveau | Description |
|--------|-------------|
| **Excellent** | Liste missions + détail + timeline + priorités P0–P4 + statuts temps réel |
| **Acceptable** | Liste et détail statiques, priorités visibles |
| **Insuffisant** | Missions absentes ou indistinguables du chat |

**Checklist :**
- [ ] `MissionTimeline` / `MissionViewer` avec étapes
- [ ] Badges priorité (`PriorityBadge`) alignés tokens
- [ ] Lien mission ↔ conversation (contexte)
- [ ] Refresh / skeleton loading

---

### 5. Touch targets (15 pts)

**Objectif :** conformité **44×44 px minimum** (WCAG 2.5.5, `--touch-min` web).

| Niveau | Description |
|--------|-------------|
| **Excellent** | Tous les contrôles interactifs ≥44 px ; safe-area iOS/Android |
| **Acceptable** | Nav principale OK, quelques icônes secondaires à 32 px avec zone étendue |
| **Insuffisant** | Boutons <32 px, nav header surchargée sur petit écran |

**Checklist :**
- [ ] `.touch-target` / `IconButton` size ≥44 sur actions primaires
- [ ] `VoiceButton` ≥44 px en usage principal
- [ ] Bottom nav mobile web avec `--bottom-nav-height`
- [ ] Espacement nav header mobile (max 5 icônes visibles sans wrap excessif)

---

### 6. Contraste & accessibilité couleur (15 pts)

**Objectif :** palette sombre `#0a0a0c`, texte `rgba(255,255,255,0.92)`, accent `#5b8def` — ratios ≥4.5:1 pour texte normal.

| Niveau | Description |
|--------|-------------|
| **Excellent** | Tokens centralisés ; `textMuted` réservé aux labels ; focus ring visible |
| **Acceptable** | Quelques hex hardcodés équivalents aux tokens |
| **Insuffisant** | Couleurs ad hoc ; texte 9 px gris sur fond glass illisible |

**Checklist :**
- [ ] Import `@tess/ui` ou `theme/tokens` — pas de `#5b8def` dispersé
- [ ] `textMuted` (48 % opacity) uniquement pour métadonnées
- [ ] États danger/warning/success depuis tokens
- [ ] Focus clavier web (`focusRing`)

---

### 7. Hiérarchie visuelle (15 pts)

**Objectif :** typographie compacte (11–15 px corps), titres discrets, glass cards — **pas d'app « consumer » surdimensionnée**.

| Niveau | Description |
|--------|-------------|
| **Excellent** | Échelle xs/sm/md/lg/xl respectée ; section titles uppercase ; espacement tokens |
| **Acceptable** | 1–2 tailles hors échelle (ex. hero 28 px isolé) |
| **Insuffisant** | Fonts >18 px répétées ; labels 9 px illisibles ; densité incohérente |

**Checklist :**
- [ ] Corps : 13 px (`sizeMd`) ; labels : 11 px (`sizeXs`) — **jamais <10 px**
- [ ] Brand « TESS » : 15–18 px max, letter-spacing maîtrisé
- [ ] Glass cards avec bordure `glassBorder` uniforme
- [ ] Grille missions/marketplace cohérente

---

## Scorecard template (/100)

Copier ce tableau par app à chaque revue UX (date + auditeur).

### tess-mobile

| Critère | Poids | Score % | Points | Notes |
|---------|-------|---------|--------|-------|
| Clarté chat | 15 | | | |
| Sheet control | 15 | | | |
| Streaming | 10 | | | |
| Mission tracking | 15 | | | |
| Touch targets | 15 | | | |
| Contraste | 15 | | | |
| Hiérarchie | 15 | | | |
| **TOTAL** | **100** | | **/100** | |

### tess-web

| Critère | Poids | Score % | Points | Notes |
|---------|-------|---------|--------|-------|
| Clarté chat | 15 | | | |
| Sheet control | 15 | | | |
| Streaming | 10 | | | |
| Mission tracking | 15 | | | |
| Touch targets | 15 | | | |
| Contraste | 15 | | | |
| Hiérarchie | 15 | | | |
| **TOTAL** | **100** | | **/100** | |

### tess-control

| Critère | Poids | Score % | Points | Notes |
|---------|-------|---------|--------|-------|
| Clarté chat | 15 | | | N/A si pas de chat — redistribuer |
| Sheet control | 15 | | | N/A — redistribuer sur metrics |
| Streaming | 10 | | | Journal temps réel |
| Mission tracking | 15 | | | |
| Touch targets | 15 | | | |
| Contraste | 15 | | | |
| Hiérarchie | 15 | | | |
| **TOTAL** | **100** | | **/100** | |

> **Control :** pour les critères N/A, réallouer le poids sur Mission tracking (+10) et Hiérarchie (+5) lors de la revue.

---

## Scores indicatifs post-audit code (Phase 0)

Audit automatisé : `node tools/ux-audit.mjs`

| App | Score estimé | Commentaire |
|-----|--------------|-------------|
| tess-mobile | **62/100** | Bon socle sheet/chat ; touch targets et typo 9 px ; tokens dupliqués |
| tess-web | **71/100** | CSS solide ; streaming partiel ; bug media queries mobile |
| tess-control | **58/100** | ControlCenter riche ; emojis sévérité ; touch 28 px |

---

## Top 10 corrections prioritaires (cross-app)

Classement par impact utilisateur × effort, issu de l'audit code + vision `attached_assets/`.

| Rang | Correction | App(s) | Impact |
|------|------------|--------|--------|
| **1** | Supprimer emojis UI (🔴🟠🟡, ✓) → Lucide + pastilles tokens | control | Vision sobre, accessibilité |
| **2** | Touch targets ≥44 px (`IconButton`, refresh, nav) | mobile, control | WCAG 2.5.5, terrain |
| **3** | Éliminer `fontSize: 9` → `sizeXs` (11 px) | mobile, control | Lisibilité |
| **4** | Unifier tokens mobile sur `@tess/ui` / `tokens.native.ts` | mobile | Cohérence design system |
| **5** | Fix media queries CSS (`globals.css` L599+) | web | Nav desktop/mobile cassée |
| **6** | Résoudre double chat (écran + sheet) | mobile | Clarté interaction |
| **7** | Brancher streaming visuel au chat web | web | Parité mobile, confiance |
| **8** | Migrer hex hardcodés → tokens | mobile, web, control | Maintenance, contraste |
| **9** | Enrichir bulles web (label TESS, timestamp, flux) | web | Clarté chat |
| **10** | Grille control responsive + stylesheet dédié | control | Opérateur tablet |

---

## Processus de revue

1. **Automatisé** — `node tools/ux-audit.mjs` (CI optionnelle, non bloquant Phase 0)
2. **Manuel** — parcours heuristique 30 min/app (chat → sheet → mission → settings)
3. **Scorecard** — remplir le template ci-dessus
4. **Corrections** — voir `mobile-corrections.md`, `web-corrections.md`, `control-corrections.md`
5. **Re-audit** — après sprint UX, cible **≥75/100** mobile/web, **≥65/100** control

---

## Principes non négociables (vision UI)

1. **Plateforme, pas chatbot** — missions et statuts système visibles
2. **Sobre** — pas d'emoji UI ; Lucide icons ; palette dark glass
3. **TESS Sheet** — interaction rapide vocale/texte, backend fait le reste
4. **Tokens uniques** — `ui/tokens.ts` source de vérité web ; `tokens.native.ts` mobile
5. **Touch-first mobile** — 44 px minimum, safe-area, haptics sur actions clés
