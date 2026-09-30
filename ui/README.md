# @tess/ui — Design System TESS

Package partage pour `tess-web`, `tess-control`, `tess-marketplace` et synchronisation tokens avec `tess-mobile`.

Esthetique **liquid glass** : fond sombre `#0a0a0c`, accent `#5b8def`, rayons 6–14 px, typo 11–15 px, espacements sur echelle 4/8/12/16/24/32.

## Installation

Les apps Next.js declarent deja la dependance workspace :

```json
"@tess/ui": "workspace:*"
```

Dans `next.config.mjs` :

```js
transpilePackages: ["@tess/ui"]
```

Pour React Native (`tess-mobile`), ajouter `@tess/ui` et importer les tokens natifs :

```ts
import { tessTokens } from "@tess/ui/tokens/native";
```

## Tokens

| Export | Usage |
|--------|-------|
| `@tess/ui` | Tokens CSS web + composants React DOM |
| `@tess/ui/tokens` | `tessTokens`, `tessColors`, `tessScale` (web) |
| `@tess/ui/tokens/native` | `tessNativeTokens` — valeurs numeriques pour RN |
| `@tess/ui/styles` | Helpers `glassStyle`, `focusRingStyle` |

### Echelle

- **Radius** : sm 6, md 10, lg 14, xl 20, sheet 24
- **Spacing** : xs 4, sm 8, md 12, lg 16, xl 24, xxl 32
- **Font** : xs 11, sm 12, md 13, lg 15, xl 18
- **Couleurs** : voir `tessColors` dans `tokens.ts`

## Composants web

```tsx
import {
  GlassCard,
  Button,
  Input,
  Badge,
  Timeline,
  StepIndicator,
  tessTokens,
} from "@tess/ui";
```

### GlassCard

Conteneur glass avec blur, bordure fine et ombre.

```tsx
<GlassCard padding="md" variant="elevated" interactive onClick={handleClick}>
  Contenu
</GlassCard>
```

Variantes : `default`, `elevated`, `accent`. Alias retrocompatible : `GlassPanel`, `glassPanelStyle`.

### Button

Variantes : `primary`, `ghost`, `danger`, `subtle`. Tailles : `sm`, `md`, `lg`.

```tsx
<Button variant="primary" size="md" loading={pending}>
  Valider
</Button>
```

### Input

Champ texte avec focus ring accent.

```tsx
<Input placeholder="Rechercher..." error={hasError} />
```

### Badge

```tsx
<Badge variant="success">Actif</Badge>
<PriorityBadge priority="P1" />
```

### Timeline

Liste verticale d'evenements avec statuts `done`, `active`, `pending`, `error`.

```tsx
<Timeline
  items={[
    { id: "1", title: "Detection", status: "done", timestamp: "14:02" },
    { id: "2", title: "Analyse", status: "active" },
  ]}
/>
```

### StepIndicator

Progression horizontale par etapes.

```tsx
<StepIndicator steps={["Scan", "Plan", "Execute"]} currentStep={1} />
```

## Do

- Utiliser `tessTokens` pour toute couleur, espacement ou rayon — ne pas hardcoder
- Privilegier `GlassCard` pour les surfaces flottantes (panneaux, cartes mission)
- Garder la typo entre 11 et 15 px pour le corps ; titres de section en uppercase 12 px
- Appliquer `variant="accent"` pour les bulles utilisateur ou elements selectionnes
- Reutiliser `Badge` / `PriorityBadge` pour les statuts P0–P4
- Sur mobile, importer `@tess/ui/tokens/native` comme source unique de verite

## Don't

- Pas de couleurs vives hors palette (sauf priorites P0–P4)
- Pas de radius > 14 px sur les composants standards (reserve `sheet` pour bottom sheets)
- Pas de fond opaque plein ecran sur les cartes — conserver la transparence glass
- Pas de styles inline arbitraires quand un token ou composant existe deja
- Ne pas importer les composants React DOM (`Button`, `Input`, etc.) dans React Native

## Adaptation mobile (React Native)

Les composants web reposent sur CSS (`backdrop-filter`, inline styles). Sur mobile, reproduire la meme API visuelle avec les primitives RN :

| Web (`@tess/ui`) | Mobile (`tess-mobile/src/components`) | Implementation RN |
|------------------|---------------------------------------|---------------------|
| `tessTokens` | `@tess/ui/tokens/native` | Valeurs numeriques |
| `GlassCard` | `GlassCard` | `expo-blur` BlurView + bordure |
| `Button` | `TessButton` | TouchableOpacity |
| `Input` | `TessInput` | TextInput |
| `Badge` | `PriorityBadge` / styles locaux | Text + border |
| `Timeline` | A creer si besoin | View + ligne verticale |
| `StepIndicator` | A creer si besoin | View flex horizontal |

### Exemple sync tokens mobile

Remplacer `apps/tess-mobile/src/theme/tokens.ts` par :

```ts
export {
  tessTokens,
  tessNativeTokens,
  type TessNativeTokens,
  type Priority,
} from "@tess/ui/tokens/native";
```

### Glass mobile

```tsx
import { BlurView } from "expo-blur";
import { tessTokens } from "@tess/ui/tokens/native";

// borderRadius: tessTokens.radius.md (number)
// backgroundColor: tessTokens.colors.glass
// BlurView intensity: tessTokens.glass.intensity
```

### Checklist parite visuelle

1. Memes couleurs (`tessColors` partage)
2. Memes rayons et espacements (numeriques vs `px`)
3. Blur natif via `expo-blur` au lieu de `backdrop-filter`
4. Boutons : memes hauteurs (`component.button.heightMd` = 36)
5. Focus : bordure accent sur Input (pas de box-shadow sur RN)

## Panels metier

Composes du design system, exportes pour les apps :

- `ChatSheet` — chat bottom sheet
- `MissionsPanel` — liste missions
- `MarketplacePanel` — grille skills
- `ControlView` — dashboard operateur

## Structure

```
ui/
  tokens.ts           # tokens CSS web
  tokens.native.ts    # tokens numeriques RN
  styles.ts           # helpers glass / focus
  components/         # composants React web
  index.ts            # barrel export
```
