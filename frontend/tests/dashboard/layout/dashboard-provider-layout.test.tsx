import type { ReactNode } from "react";
import { act, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import DashboardLayout from "@/app/dashboard/layout";

const routerState = vi.hoisted(() => ({ pathname: "/dashboard/settings/providers" }));

vi.mock("next/navigation", () => ({
  usePathname: () => routerState.pathname,
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

vi.mock("@/app/context/AuthContext", () => ({
  useAuth: () => ({
    user: { email: "provider-layout@example.test", roles: ["admin"] },
    logout: vi.fn(),
    loading: false,
    userDisabled: false,
  }),
}));

vi.mock("@/app/context/ThemeContext", () => ({
  useTheme: () => ({ theme: "dark", toggleTheme: vi.fn() }),
}));

vi.mock("@/app/components/layout/AuthGuard", () => ({
  default: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

vi.mock("@/app/components/dashboard/SystemStatus", () => ({
  default: (props: { compact?: boolean }) => (
    <div data-testid="system-status" data-compact={String(Boolean(props?.compact))} />
  ),
}));
vi.mock("@/app/components/layout/NotificationCenter", () => ({
  default: (props: { compact?: boolean }) => (
    <div data-testid="notification-center" data-compact={String(Boolean(props?.compact))} />
  ),
}));
vi.mock("@/app/components/ui/brand/AverQelLogo", () => ({
  default: (props: {
    size?: string;
    showWordmark?: boolean;
    animateWordmark?: boolean;
    wordmarkVisible?: boolean;
  }) => (
    <span
      data-testid="averqel-nav-logo"
      data-size={props.size}
      data-show-wordmark={String(props.showWordmark)}
      data-animate-wordmark={String(props.animateWordmark)}
      data-wordmark-visible={String(props.wordmarkVisible)}
    />
  ),
}));
vi.mock("@/app/components/ui/navigation/Breadcrumbs", () => ({ default: () => null }));
vi.mock("@/app/components/dashboard/BetaNoticeBanner", () => ({
  default: () => <div data-testid="beta-notice" />,
}));
vi.mock("@/app/components/providers/codex/CodexRuntimeBridge", () => ({ default: () => null }));

describe("dashboard provider route layout", () => {
  it("bounds provider settings to the workspace while retaining the beta banner", () => {
    const previousWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });

    try {
      render(
        <DashboardLayout>
          <div data-testid="provider-route-content" />
        </DashboardLayout>,
      );

      expect(screen.getByRole("main")).toHaveClass("overflow-y-hidden");
      expect(screen.getByTestId("beta-notice")).toBeInTheDocument();
      expect(screen.getByLabelText("DeepSpace controls")).toHaveAttribute(
        "id",
        "header-layout-controls",
      );
      const navLogo = screen.getByTestId("averqel-nav-logo");
      expect(navLogo).toHaveAttribute("data-size", "footer");
      expect(navLogo).toHaveAttribute("data-show-wordmark", "true");
      expect(navLogo).toHaveAttribute("data-wordmark-visible", "true");

      const routeContent = screen.getByTestId("provider-route-content");
      expect(routeContent.parentElement).toHaveClass("flex", "min-h-0", "flex-1", "flex-col");
      expect(routeContent.parentElement?.parentElement).toHaveClass(
        "h-full",
        "min-h-0",
        "flex-col",
      );
      expect(routeContent.closest("div.relative")).toHaveClass(
        "overflow-x-clip",
        "overflow-y-clip",
      );
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("lets the DeepSpace settings editor use its natural scroll height", () => {
    const previousWidth = window.innerWidth;
    const previousPathname = routerState.pathname;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });
    routerState.pathname = "/dashboard/settings/deepspace";

    try {
      render(
        <DashboardLayout>
          <div data-testid="deepspace-settings-route-content" />
        </DashboardLayout>,
      );

      expect(screen.getByRole("main")).toHaveClass("overflow-y-auto");
      expect(screen.getByTestId("deepspace-settings-route-content").parentElement).toHaveClass(
        "w-full",
      );
      expect(screen.getByTestId("deepspace-settings-route-content").parentElement).not.toHaveClass(
        "h-full",
      );
    } finally {
      routerState.pathname = previousPathname;
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("portals utility controls into the Electron titlebar slot when present and falls back to the header otherwise", async () => {
    const titlebarActions = document.createElement("div");
    titlebarActions.id = "averqel-electron-titlebar-actions";
    document.body.append(titlebarActions);

    try {
      render(
        <DashboardLayout>
          <div data-testid="titlebar-portal-content" />
        </DashboardLayout>,
      );

      const header = screen.getByRole("banner");
      const status = screen.getByTestId("system-status");
      const notifications = screen.getByTestId("notification-center");
      const themeButton = screen.getByRole("button", { name: "Switch to light mode" });

      expect(titlebarActions).toContainElement(status);
      expect(titlebarActions).toContainElement(notifications);
      expect(titlebarActions).toContainElement(themeButton);
      expect(status).toHaveAttribute("data-compact", "true");
      expect(notifications).toHaveAttribute("data-compact", "true");
      expect(header).not.toContainElement(status);
      expect(header).not.toContainElement(notifications);
      expect(header).not.toContainElement(themeButton);

      await act(async () => {
        titlebarActions.remove();
        await Promise.resolve();
      });

      await vi.waitFor(() => {
        expect(screen.getByRole("banner")).toContainElement(screen.getByTestId("system-status"));
      });
      expect(screen.getByRole("banner")).toContainElement(
        screen.getByTestId("notification-center"),
      );
      expect(screen.getByRole("banner")).toContainElement(
        screen.getByRole("button", { name: "Switch to light mode" }),
      );
      expect(screen.getByTestId("system-status")).toHaveAttribute("data-compact", "false");
    } finally {
      titlebarActions.remove();
    }
  });
});
