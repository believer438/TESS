/** Design tokens TESS — palette sobre, liquid glass (source web CSS) */

import { tessDarkPalette } from "./theme/palettes";

const px = (n: number) => `${n}px` as const;

/** Valeurs numeriques partagees — voir tokens.native.ts pour React Native */
export const tessScale = {
  radius: { sm: 6, md: 10, lg: 14, xl: 20, sheet: 24 },
  spacing: { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 },
  fontSize: { xs: 11, sm: 12, md: 13, lg: 15, xl: 18 },
  fontWeight: { regular: 400, medium: 500, semibold: 600, bold: 700 },
  lineHeight: { tight: 1.25, normal: 1.45, relaxed: 1.6 },
  zIndex: { base: 0, dropdown: 50, sheet: 100, modal: 200, toast: 300 },
} as const;

/** Palette statique (sombre) — React Native et fallback SSR */
export const tessColors = tessDarkPalette;

export type Priority = keyof typeof tessColors.priority;

/**
 * Couleurs web liées aux variables CSS — suivent data-theme automatiquement.
 * Préférer useTheme().colors pour la logique React ; tessTokens.colors pour le style inline/CSS-in-JS.
 */
export const tessCssColors = {
  bg: "var(--tess-bg)",
  bgElevated: "var(--tess-bg-elevated)",
  bgSurface: "var(--tess-bg-surface)",
  glass: "var(--tess-glass)",
  glassHover: "var(--tess-glass-hover)",
  glassBorder: "var(--tess-glass-border)",
  glassBorderStrong: "var(--tess-glass-border-strong)",
  text: "var(--tess-text)",
  textMuted: "var(--tess-text-muted)",
  textDisabled: "var(--tess-text-disabled)",
  accent: "var(--tess-accent)",
  accentHover: "var(--tess-accent-hover)",
  accentMuted: "var(--tess-accent-muted)",
  accentSubtle: "var(--tess-accent-subtle)",
  danger: "var(--tess-danger)",
  dangerMuted: "var(--tess-danger-muted)",
  warning: "var(--tess-warning)",
  warningMuted: "var(--tess-warning-muted)",
  success: "var(--tess-success)",
  successMuted: "var(--tess-success-muted)",
  focusRing: "var(--tess-focus-ring)",
  overlay: "var(--tess-overlay)",
  onAccent: "var(--tess-on-accent)",
  priority: {
    P0: "var(--tess-priority-p0)",
    P1: "var(--tess-priority-p1)",
    P2: "var(--tess-priority-p2)",
    P3: "var(--tess-priority-p3)",
    P4: "var(--tess-priority-p4)",
  },
} as const;

export const tessTokens = {
  colors: tessCssColors,
  radius: {
    sm: px(tessScale.radius.sm),
    md: px(tessScale.radius.md),
    lg: px(tessScale.radius.lg),
    xl: px(tessScale.radius.xl),
    sheet: `${tessScale.radius.sheet}px ${tessScale.radius.sheet}px 0 0`,
    full: "9999px",
  },
  font: {
    family: "'Inter', system-ui, -apple-system, sans-serif",
    sizeXs: px(tessScale.fontSize.xs),
    sizeSm: px(tessScale.fontSize.sm),
    sizeMd: px(tessScale.fontSize.md),
    sizeLg: px(tessScale.fontSize.lg),
    sizeXl: px(tessScale.fontSize.xl),
    weight: tessScale.fontWeight,
    lineHeight: tessScale.lineHeight,
  },
  spacing: {
    xs: px(tessScale.spacing.xs),
    sm: px(tessScale.spacing.sm),
    md: px(tessScale.spacing.md),
    lg: px(tessScale.spacing.lg),
    xl: px(tessScale.spacing.xl),
    xxl: px(tessScale.spacing.xxl),
  },
  glass: {
    backdrop: "blur(20px) saturate(160%)",
    backdropStrong: "blur(28px) saturate(180%)",
    shadow: "var(--tess-glass-shadow)",
    shadowElevated: "var(--tess-glass-shadow-elevated)",
    highlight: "var(--tess-glass-highlight)",
    tint: "dark" as const,
    intensity: 40,
  },
  motion: {
    fast: "0.12s ease",
    normal: "0.18s ease",
    slow: "0.28s ease",
  },
  zIndex: tessScale.zIndex,
  component: {
    button: {
      heightSm: px(28),
      heightMd: px(36),
      heightLg: px(44),
      paddingXSm: px(12),
      paddingXMd: px(16),
      paddingXLg: px(20),
    },
    input: {
      height: px(40),
      paddingX: px(14),
      paddingY: px(10),
    },
    iconButton: {
      size: px(44),
    },
  },
} as const;

export type TessTokens = typeof tessTokens;
