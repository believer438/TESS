"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  getPalette,
  THEME_STORAGE_KEY,
  type TessColorPalette,
  type TessThemeMode,
} from "./palettes";

export interface TessThemeContextValue {
  mode: TessThemeMode;
  colors: TessColorPalette;
  setMode: (mode: TessThemeMode) => void;
  toggleMode: () => void;
}

const TessThemeContext = createContext<TessThemeContextValue | null>(null);

function readStoredMode(): TessThemeMode {
  if (typeof window === "undefined") return "dark";
  const stored = localStorage.getItem(THEME_STORAGE_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function applyDomTheme(mode: TessThemeMode) {
  if (typeof document === "undefined") return;
  document.documentElement.setAttribute("data-theme", mode);
  document.documentElement.style.colorScheme = mode;
}

export interface ThemeProviderProps {
  children: ReactNode;
  defaultMode?: TessThemeMode;
}

export function ThemeProvider({ children, defaultMode }: ThemeProviderProps) {
  const [mode, setModeState] = useState<TessThemeMode>(() => defaultMode ?? readStoredMode());

  const setMode = useCallback((next: TessThemeMode) => {
    setModeState(next);
    localStorage.setItem(THEME_STORAGE_KEY, next);
    applyDomTheme(next);
  }, []);

  const toggleMode = useCallback(() => {
    setMode(mode === "dark" ? "light" : "dark");
  }, [mode, setMode]);

  useEffect(() => {
    applyDomTheme(mode);
  }, [mode]);

  const value = useMemo<TessThemeContextValue>(
    () => ({
      mode,
      colors: getPalette(mode),
      setMode,
      toggleMode,
    }),
    [mode, setMode, toggleMode],
  );

  return <TessThemeContext.Provider value={value}>{children}</TessThemeContext.Provider>;
}

export function useTheme(): TessThemeContextValue {
  const ctx = useContext(TessThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used within ThemeProvider");
  }
  return ctx;
}

export function ThemeToggle({ className }: { className?: string }) {
  const { mode, toggleMode } = useTheme();

  return (
    <button
      type="button"
      className={className}
      onClick={toggleMode}
      aria-label={mode === "dark" ? "Activer le mode clair" : "Activer le mode sombre"}
      title={mode === "dark" ? "Mode clair" : "Mode sombre"}
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        minWidth: "44px",
        minHeight: "44px",
        borderRadius: "10px",
        border: "1px solid var(--tess-glass-border)",
        background: "var(--tess-glass)",
        color: "var(--tess-text)",
        cursor: "pointer",
        fontSize: "18px",
        transition: "background 0.15s ease, border-color 0.15s ease",
      }}
    >
      {mode === "dark" ? "☀️" : "🌙"}
    </button>
  );
}
