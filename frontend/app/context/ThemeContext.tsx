"use client";

import React, {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { flushSync } from "react-dom";

type Theme = "dark" | "light";

export interface ThemeTransitionOrigin {
  x: number;
  y: number;
}

interface ActiveWave {
  id: number;
  x: number;
  y: number;
  diameter: number;
  targetTheme: Theme;
}

interface ThemeContextType {
  theme: Theme;
  setTheme: (theme: Theme, origin?: ThemeTransitionOrigin) => void;
  toggleTheme: (origin?: ThemeTransitionOrigin) => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

const THEME_STORAGE_KEY = "averqel-theme";
const THEME_CHANGE_EVENT = "averqel-theme-change";

function readThemeSnapshot(): Theme {
  if (typeof window === "undefined") {
    return "dark";
  }
  const savedTheme = localStorage.getItem(THEME_STORAGE_KEY);
  return savedTheme === "light" ? "light" : "dark";
}

function subscribeThemeStore(onStoreChange: () => void) {
  if (typeof window === "undefined") {
    return () => {};
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === THEME_STORAGE_KEY) {
      onStoreChange();
    }
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(THEME_CHANGE_EVENT, onStoreChange as EventListener);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(THEME_CHANGE_EVENT, onStoreChange as EventListener);
  };
}

function getServerThemeSnapshot(): Theme {
  return "dark";
}

type DocumentWithViewTransition = Document & {
  startViewTransition?: (callback: () => void) => {
    finished: Promise<void>;
  };
};

const WAVE_OVERLAY_DURATION_MS = 900;

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore<Theme>(
    subscribeThemeStore,
    readThemeSnapshot,
    getServerThemeSnapshot,
  );
  const [activeWave, setActiveWave] = useState<ActiveWave | null>(null);
  const waveTimerRef = useRef<number | null>(null);
  const waveIdRef = useRef(0);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
  }, [theme]);

  useEffect(() => {
    return () => {
      if (waveTimerRef.current !== null) {
        window.clearTimeout(waveTimerRef.current);
      }
    };
  }, []);

  const commitTheme = (nextTheme: Theme) => {
    localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
    document.documentElement.classList.toggle("dark", nextTheme === "dark");
    window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
  };

  const setTheme = (nextTheme: Theme, origin?: ThemeTransitionOrigin) => {
    if (typeof window === "undefined") {
      return;
    }

    const prefersReducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (prefersReducedMotion || nextTheme === theme) {
      commitTheme(nextTheme);
      return;
    }

    const x = origin?.x ?? window.innerWidth - 48;
    const y = origin?.y ?? 24;
    const endRadius = Math.hypot(
      Math.max(x, window.innerWidth - x),
      Math.max(y, window.innerHeight - y),
    );

    const root = document.documentElement;
    root.style.setProperty("--theme-wave-x", `${x}px`);
    root.style.setProperty("--theme-wave-y", `${y}px`);
    root.style.setProperty("--theme-wave-r", `${endRadius}px`);

    if (waveTimerRef.current !== null) {
      window.clearTimeout(waveTimerRef.current);
    }
    const nextWaveId = waveIdRef.current + 1;
    waveIdRef.current = nextWaveId;
    setActiveWave({
      id: nextWaveId,
      x,
      y,
      diameter: endRadius * 2,
      targetTheme: nextTheme,
    });
    waveTimerRef.current = window.setTimeout(() => {
      setActiveWave((current) => (current?.id === nextWaveId ? null : current));
      waveTimerRef.current = null;
    }, WAVE_OVERLAY_DURATION_MS);

    const doc = document as DocumentWithViewTransition;
    if (typeof doc.startViewTransition === "function") {
      root.dataset.themeTransition = nextTheme;
      try {
        const transition = doc.startViewTransition(() => {
          flushSync(() => {
            commitTheme(nextTheme);
          });
        });
        void transition.finished.finally(() => {
          delete root.dataset.themeTransition;
        });
        return;
      } catch {
        delete root.dataset.themeTransition;
      }
    }

    commitTheme(nextTheme);
  };

  const toggleTheme = (origin?: ThemeTransitionOrigin) =>
    setTheme(theme === "dark" ? "light" : "dark", origin);

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
      {activeWave ? (
        <div
          key={activeWave.id}
          data-testid="theme-wave-overlay"
          data-target-theme={activeWave.targetTheme}
          aria-hidden="true"
          className="theme-scifi-wave-overlay"
          style={
            {
              "--theme-wave-x": `${activeWave.x}px`,
              "--theme-wave-y": `${activeWave.y}px`,
              "--theme-wave-diameter": `${activeWave.diameter}px`,
            } as React.CSSProperties
          }
        >
          <span className="theme-scifi-wave-ring theme-scifi-wave-ring--primary" />
          <span className="theme-scifi-wave-ring theme-scifi-wave-ring--secondary" />
        </div>
      ) : null}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const context = useContext(ThemeContext);
  if (context === undefined) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }
  return context;
}
