import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import CodexRuntimeBridge from "@/app/components/providers/codex/CodexRuntimeBridge";

const routerPush = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: routerPush }),
}));

vi.mock("@/lib/api", () => ({
  fetchWithAuth: vi
    .fn()
    .mockResolvedValue(new Response(JSON.stringify({ ticket: "t1" }), { status: 200 })),
  getApiBaseUrl: () => "http://127.0.0.1:8000",
}));

describe("Desktop shell integration in CodexRuntimeBridge", () => {
  beforeEach(() => {
    routerPush.mockReset();
  });

  it("navigates on averqel:// deep links and OS notification clicks", () => {
    const callbacks: {
      deepLink?: (payload: {
        rawUrl: string;
        host: string;
        route: string;
        params: Record<string, string>;
      }) => void;
      notification?: (payload: {
        tag: string;
        route?: string | null;
        conversationId?: string | null;
      }) => void;
    } = {};
    const readySpy = vi.fn().mockResolvedValue([]);

    Object.defineProperty(window, "electron", {
      configurable: true,
      value: {
        isElectron: true,
        deepLinks: {
          ready: readySpy,
          onNavigate: (cb: NonNullable<typeof callbacks.deepLink>) => {
            callbacks.deepLink = cb;
            return () => {};
          },
        },
        notifications: {
          onActivated: (cb: NonNullable<typeof callbacks.notification>) => {
            callbacks.notification = cb;
            return () => {};
          },
        },
      },
    });

    render(<CodexRuntimeBridge />);

    expect(readySpy).toHaveBeenCalledTimes(1);
    expect(callbacks.deepLink).toBeTypeOf("function");
    expect(callbacks.notification).toBeTypeOf("function");

    callbacks.deepLink?.({
      rawUrl: "averqel://deepspace?chatId=chat-42",
      host: "deepspace",
      route: "/dashboard/deepspace?chatId=chat-42",
      params: { chatId: "chat-42" },
    });
    expect(routerPush).toHaveBeenCalledWith("/dashboard/deepspace?chatId=chat-42");

    callbacks.notification?.({
      tag: "deepspace-run-chat-99",
      route: "/dashboard/deepspace?chatId=chat-99",
      conversationId: "chat-99",
    });
    expect(routerPush).toHaveBeenCalledWith("/dashboard/deepspace?chatId=chat-99");
  });
});
