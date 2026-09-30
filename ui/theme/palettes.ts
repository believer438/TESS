/** Palettes TESS — mode clair (propre, contrasté) et mode sombre (textes lumineux) */

export type TessThemeMode = "light" | "dark";

export interface TessColorPalette {
  bg: string;
  bgElevated: string;
  bgSurface: string;
  glass: string;
  glassHover: string;
  glassBorder: string;
  glassBorderStrong: string;
  text: string;
  textMuted: string;
  textDisabled: string;
  accent: string;
  accentHover: string;
  accentMuted: string;
  accentSubtle: string;
  danger: string;
  dangerMuted: string;
  warning: string;
  warningMuted: string;
  success: string;
  successMuted: string;
  focusRing: string;
  overlay: string;
  onAccent: string;
  priority: {
    P0: string;
    P1: string;
    P2: string;
    P3: string;
    P4: string;
  };
}

/** Mode sombre — surfaces profondes, textes lumineux */
export const tessDarkPalette: TessColorPalette = {
  bg: "#0c0e14",
  bgElevated: "rgba(22, 26, 36, 0.88)",
  bgSurface: "rgba(255, 255, 255, 0.04)",
  glass: "rgba(255, 255, 255, 0.09)",
  glassHover: "rgba(255, 255, 255, 0.13)",
  glassBorder: "rgba(255, 255, 255, 0.14)",
  glassBorderStrong: "rgba(255, 255, 255, 0.22)",
  text: "rgba(255, 255, 255, 0.97)",
  textMuted: "rgba(255, 255, 255, 0.68)",
  textDisabled: "rgba(255, 255, 255, 0.38)",
  accent: "#38bdf8",
  accentHover: "#7dd3fc",
  accentMuted: "rgba(56, 189, 248, 0.28)",
  accentSubtle: "rgba(56, 189, 248, 0.14)",
  danger: "#f87171",
  dangerMuted: "rgba(248, 113, 113, 0.22)",
  warning: "#fbbf24",
  warningMuted: "rgba(251, 191, 36, 0.22)",
  success: "#4ade80",
  successMuted: "rgba(74, 222, 128, 0.22)",
  focusRing: "rgba(56, 189, 248, 0.5)",
  overlay: "rgba(0, 0, 0, 0.55)",
  onAccent: "#ffffff",
  priority: {
    P0: "#f87171",
    P1: "#fb923c",
    P2: "#fbbf24",
    P3: "#38bdf8",
    P4: "rgba(255, 255, 255, 0.42)",
  },
};

/** Mode clair — fond neutre, contrastes nets, accents sky */
export const tessLightPalette: TessColorPalette = {
  bg: "#f8fafc",
  bgElevated: "#ffffff",
  bgSurface: "rgba(15, 23, 42, 0.04)",
  glass: "rgba(255, 255, 255, 0.88)",
  glassHover: "#ffffff",
  glassBorder: "rgba(15, 23, 42, 0.1)",
  glassBorderStrong: "rgba(15, 23, 42, 0.16)",
  text: "#0f172a",
  textMuted: "#64748b",
  textDisabled: "#94a3b8",
  accent: "#0284c7",
  accentHover: "#0369a1",
  accentMuted: "rgba(2, 132, 199, 0.12)",
  accentSubtle: "rgba(2, 132, 199, 0.06)",
  danger: "#dc2626",
  dangerMuted: "rgba(220, 38, 38, 0.1)",
  warning: "#d97706",
  warningMuted: "rgba(217, 119, 6, 0.12)",
  success: "#059669",
  successMuted: "rgba(5, 150, 105, 0.12)",
  focusRing: "rgba(2, 132, 199, 0.4)",
  overlay: "rgba(15, 23, 42, 0.45)",
  onAccent: "#ffffff",
  priority: {
    P0: "#dc2626",
    P1: "#ea580c",
    P2: "#d97706",
    P3: "#0284c7",
    P4: "#94a3b8",
  },
};

export function getPalette(mode: TessThemeMode): TessColorPalette {
  return mode === "light" ? tessLightPalette : tessDarkPalette;
}

export const THEME_STORAGE_KEY = "tess-theme-mode";
