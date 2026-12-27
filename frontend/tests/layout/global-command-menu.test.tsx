import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import GlobalCommandMenu from "@/app/components/layout/GlobalCommandMenu";

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: pushMock,
  }),
}));

vi.mock("@/lib/api", () => ({
  fetchWithAuth: vi.fn(async (url: string) => {
    if (url === "/deepspace/chats") {
      return {
        ok: true,
        json: async () => ({ items: [{ id: "ds-1", title: "Release Audit Chat" }] }),
      };
    }
    if (url === "/chats") {
      return {
        ok: true,
        json: async () => ({ items: [{ id: "q-1", title: "Quarterly Revenue Q&A" }] }),
      };
    }
    return { ok: false, json: async () => ({ items: [] }) };
  }),
}));

vi.mock("@/lib/api/documents", () => ({
  listDocuments: vi.fn(async () => [
    {
      document_id: "doc-42",
      filename: "financials-2026.csv",
      content_type: "text/csv",
      status: "ready",
    },
  ]),
}));

vi.mock("@/lib/api/connectors", () => ({
  listConnectors: vi.fn(async () => [
    {
      id: "conn-1",
      name: "Engineering Drive",
      integration_id: "google_drive",
      status: "connected",
    },
  ]),
}));

vi.mock("@/lib/domain/providers-api", () => ({
  listProviders: vi.fn(async () => [
    {
      id: "prov-1",
      display_name: "DeepSeek Primary",
      provider_type: "deepseek",
      default_chat_model: "deepseek-chat",
    },
  ]),
}));

vi.mock("@/lib/domain/mcp-api", () => ({
  listMCPServers: vi.fn(async () => [
    { id: "mcp-1", name: "Gmail MCP", transport: "stdio", provider_slug: "gmail" },
  ]),
}));

describe("GlobalCommandMenu", () => {
  beforeEach(() => {
    pushMock.mockReset();
  });

  it("opens on Cmd+K / Ctrl+K, filters across chats/files/sources/providers, and navigates on Enter", async () => {
    render(<GlobalCommandMenu />);

    expect(screen.queryByRole("dialog", { name: "Global Command Menu" })).toBeNull();

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });

    const dialog = await screen.findByRole("dialog", { name: "Global Command Menu" });
    expect(dialog).toBeTruthy();

    await waitFor(() => {
      expect(screen.getByText("Release Audit Chat")).toBeTruthy();
      expect(screen.getByText("financials-2026.csv")).toBeTruthy();
      expect(screen.getByText("Engineering Drive")).toBeTruthy();
      expect(screen.getByText("DeepSeek Primary")).toBeTruthy();
      expect(screen.getByText("Gmail MCP")).toBeTruthy();
    });

    const input = screen.getByPlaceholderText(/Jump to chats, documents/i);
    fireEvent.change(input, { target: { value: "Release Audit" } });

    expect(screen.getByText("Release Audit Chat")).toBeTruthy();
    expect(screen.queryByText("financials-2026.csv")).toBeNull();

    fireEvent.keyDown(input, { key: "Enter" });
    expect(pushMock).toHaveBeenCalledWith("/dashboard/deepspace?conversation=ds-1");
    expect(screen.queryByRole("dialog", { name: "Global Command Menu" })).toBeNull();
  });

  it("closes when Escape is pressed", async () => {
    render(<GlobalCommandMenu />);
    fireEvent.keyDown(window, { key: "k", metaKey: true });

    const input = await screen.findByPlaceholderText(/Jump to chats, documents/i);
    fireEvent.keyDown(input, { key: "Escape" });

    expect(screen.queryByRole("dialog", { name: "Global Command Menu" })).toBeNull();
  });
});
