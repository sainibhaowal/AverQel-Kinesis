import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ThemeProvider, useTheme } from "@/app/context/ThemeContext";

function ThemeHarness() {
  const { theme, toggleTheme } = useTheme();
  return (
    <button
      type="button"
      onClick={(event) => {
        toggleTheme({ x: event.clientX || 120, y: event.clientY || 40 });
      }}
    >
      Theme: {theme}
    </button>
  );
}

describe("ThemeProvider sci-fi wave transition", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.classList.remove("dark");
    delete document.documentElement.dataset.themeTransition;
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    Reflect.deleteProperty(document, "startViewTransition");
  });

  it("sets wave origin CSS vars, renders the wave overlay, and clears it after the animation", () => {
    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    const button = screen.getByRole("button", { name: "Theme: dark" });
    fireEvent.click(button, { clientX: 160, clientY: 32 });

    expect(screen.getByRole("button", { name: "Theme: light" })).toBeInTheDocument();
    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.style.getPropertyValue("--theme-wave-x")).toBe("160px");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-y")).toBe("32px");
    expect(document.documentElement.style.getPropertyValue("--theme-wave-r")).toMatch(/px$/);

    const overlay = screen.getByTestId("theme-wave-overlay");
    expect(overlay).toHaveAttribute("data-target-theme", "light");

    act(() => {
      vi.advanceTimersByTime(950);
    });

    expect(screen.queryByTestId("theme-wave-overlay")).not.toBeInTheDocument();
  });

  it("uses document.startViewTransition when supported and cleans up data-theme-transition", async () => {
    let resolveFinished!: () => void;
    const finished = new Promise<void>((resolve) => {
      resolveFinished = resolve;
    });
    const startViewTransition = vi.fn((cb: () => void) => {
      cb();
      return { finished };
    });
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransition,
    });

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Theme: dark" }), {
      clientX: 200,
      clientY: 48,
    });

    expect(startViewTransition).toHaveBeenCalledTimes(1);
    expect(document.documentElement.dataset.themeTransition).toBe("light");

    await act(async () => {
      resolveFinished();
      await finished;
    });

    expect(document.documentElement.dataset.themeTransition).toBeUndefined();
  });

  it("skips wave animation when prefers-reduced-motion is enabled", () => {
    const startViewTransition = vi.fn();
    Object.defineProperty(document, "startViewTransition", {
      configurable: true,
      value: startViewTransition,
    });
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)",
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Theme: dark" }));

    expect(screen.getByRole("button", { name: "Theme: light" })).toBeInTheDocument();
    expect(startViewTransition).not.toHaveBeenCalled();
    expect(screen.queryByTestId("theme-wave-overlay")).not.toBeInTheDocument();
  });
});
