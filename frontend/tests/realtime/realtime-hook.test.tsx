import { act, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getApiBaseUrl = vi.hoisted(() => vi.fn(() => "http://127.0.0.1:10000/api/v1"));

vi.mock("@/lib/api", () => ({ getApiBaseUrl }));

import { useRealtimeEvents } from "@/lib/domain/realtime";

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  readyState = MockWebSocket.CONNECTING;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    MockWebSocket.instances.push(this);
  }

  close() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.();
  }
}

describe("realtime WebSocket lifecycle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    MockWebSocket.instances = [];
    localStorage.setItem("averqel_token", "test-token");
    localStorage.setItem("averqel_tenant_id", "tenant-1");
    localStorage.setItem("averqel_user", JSON.stringify({ id: "user-1" }));
    vi.stubGlobal("WebSocket", MockWebSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("opens only one socket after React Strict Mode replays the effect", () => {
    const wrapper = ({ children }: { children: React.ReactNode }) => (
      <StrictMode>{children}</StrictMode>
    );
    const { unmount } = renderHook(() => useRealtimeEvents(vi.fn()), { wrapper });

    expect(MockWebSocket.instances).toHaveLength(0);
    act(() => vi.advanceTimersByTime(0));

    expect(MockWebSocket.instances).toHaveLength(1);
    expect(MockWebSocket.instances[0].url).toContain("/realtime/ws");
    unmount();
  });
});
