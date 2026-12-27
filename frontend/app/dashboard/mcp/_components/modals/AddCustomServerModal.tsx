"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useCallback, useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import { useSearchParams } from "next/navigation";
import { useRouter } from "next/navigation";
import {
  PlugZap,
  Search,
  Plus,
  Globe,
  Key,
  Terminal,
  X,
  AlertCircle,
  Cpu,
  Server,
  Sparkles,
  Copy,
  Check,
  RefreshCw,
  Trash2,
  ExternalLink,
} from "lucide-react";

import {
  connectComposioToolkit,
  connectMarketplaceEntry,
  mcpStdioLaunchConfirmation,
  createCustomMCPServer,
  deleteMCPServer,
  getMarketplace,
  getMarketplaceFacets,
  listComposioToolkits,
  listMCPServers,
  localMCPLaunchConfirmation,
  refreshMCPServer,
  startComposioConnect,
  startMCPServerOAuth,
  toggleMCPServer,
  type MCPComposioToolkit,
  type MCPConnection,
  type MCPMarketplaceFacets,
  type MCPMarketplaceEntry,
  type MarketplaceQuery,
} from "@/lib/domain/mcp-api";

import MCPMarketplaceCard, { MCPLogo } from "../cards/MCPMarketplaceCard";
import MCPHealthStatus from "../cards/MCPHealthStatus";
import MCPFilterSelect from "../controls/MCPFilterSelect";
import MCPToggleSwitch from "../controls/MCPToggleSwitch";
import MCPDetailDialog from "./MCPDetailDialog";
import ComposioConnectWarningModal from "./ComposioConnectWarningModal";
import toast from "react-hot-toast";
import { readMCPActiveContext } from "@/lib/domain/mcp-context";
import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { averqelConfirm } from "@/app/components/ui/overlays/AverQelDialogHost";

import { PRESET_TEMPLATES, transportLabel, type PresetTemplate } from "./mcp-page-shared";

export function AddCustomServerModal({
  initialPreset,
  onClose,
  onCreated,
}: {
  initialPreset?: PresetTemplate | null;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [name, setName] = useState(initialPreset?.name || "");
  const [transport, setTransport] = useState<"streamable_http" | "sse" | "stdio">(
    initialPreset?.transport || "stdio",
  );
  const [serverUrl, setServerUrl] = useState(initialPreset?.serverUrl || "");
  const [authToken, setAuthToken] = useState("");
  const [authHeader, setAuthHeader] = useState("Authorization");
  const [command, setCommand] = useState(initialPreset?.command || "npx");
  const [args, setArgs] = useState(initialPreset?.args || "");
  const [description, setDescription] = useState(initialPreset?.description || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const applyPreset = (preset: PresetTemplate) => {
    setName(preset.name);
    setTransport(preset.transport);
    setCommand(preset.command || "npx");
    setArgs(preset.args || "");
    setServerUrl(preset.serverUrl || "");
    setDescription(preset.description);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("Please provide a name for this MCP server.");
      return;
    }
    if (transport !== "stdio" && !serverUrl.trim()) {
      setError("Please provide a server endpoint URL starting with http:// or https://");
      return;
    }
    const parsedArgs = args
      .split(" ")
      .map((a) => a.trim())
      .filter(Boolean);
    if (transport === "stdio") {
      const confirmation = localMCPLaunchConfirmation(name.trim(), command.trim(), parsedArgs);
      if (!confirmation) {
        setError("Please provide a valid local MCP command.");
        return;
      }
      if (!(await averqelConfirm(confirmation))) return;
    }
    setSaving(true);
    setError(null);
    try {
      await createCustomMCPServer({
        name: name.trim(),
        server_url: transport === "stdio" ? "stdio://local" : serverUrl.trim(),
        transport,
        auth_token: authToken.trim() || undefined,
        auth_header: authHeader.trim() || "Authorization",
        command: transport === "stdio" ? command.trim() : undefined,
        args: transport === "stdio" ? parsedArgs : undefined,
        confirm_local_launch: transport === "stdio",
        description: description.trim() || undefined,
      });
      onCreated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect custom MCP server");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="animate-in fade-in fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-md duration-150">
      <div className="border-glass-border bg-surface-0/98 animate-in zoom-in-95 w-full max-w-xl space-y-5 rounded-2xl border p-6 text-slate-800 shadow-2xl backdrop-blur-xl duration-150 dark:border-white/15 dark:bg-[#0b1016]/98 dark:text-white">
        <div className="flex items-start justify-between">
          <div className="space-y-1">
            <h2 className="flex items-center gap-2 text-xl font-bold text-slate-900 dark:text-white">
              <Sparkles className="h-5 w-5 text-emerald-500 dark:text-emerald-400" /> Add Custom MCP
              Server
            </h2>
            <p className="text-xs text-slate-500 dark:text-white/60">
              Run local stdio CLI commands or connect custom SSE/HTTP endpoints directly.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 dark:text-white/50 dark:hover:bg-white/10 dark:hover:text-white"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* 1-Click Preset Selector */}
        <div className="space-y-1.5">
          <label className="block text-[11px] font-semibold tracking-wider text-slate-600 uppercase dark:text-white/60">
            1-Click Preset Templates
          </label>
          <div className="flex flex-wrap gap-1.5">
            {PRESET_TEMPLATES.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p)}
                className="border-glass-border bg-surface-1/80 flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:border-emerald-500/40 hover:bg-emerald-50 hover:text-emerald-950 dark:border-white/10 dark:bg-white/5 dark:text-white/80 dark:hover:border-emerald-400/40 dark:hover:bg-white/10 dark:hover:text-white"
              >
                <span>{p.icon}</span>
                <span>{p.name}</span>
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div className="flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-700 dark:text-red-300">
            <AlertCircle className="h-4 w-4 shrink-0 text-red-500 dark:text-red-400" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
              Server Name
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Postgres Local, Internal SSE API"
              className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 transition focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400 dark:focus:bg-white/[0.08] dark:focus:ring-emerald-400"
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
              Transport Type
            </label>
            <div className="grid grid-cols-3 gap-2">
              {[
                { id: "stdio", label: "Local Stdio", desc: "CLI command on PC" },
                { id: "sse", label: "Remote SSE", desc: "Server-Sent Events" },
                { id: "streamable_http", label: "Streamable HTTP", desc: "HTTP POST endpoint" },
              ].map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setTransport(t.id as "stdio" | "sse" | "streamable_http")}
                  className={`rounded-xl border p-2.5 text-left transition ${
                    transport === t.id
                      ? "border-emerald-500/50 bg-emerald-500/12 text-emerald-950 shadow-[0_0_12px_rgba(16,185,129,0.18)] dark:border-emerald-400/50 dark:bg-emerald-500/20 dark:text-white"
                      : "border-glass-border bg-surface-1/70 hover:bg-surface-2 text-slate-600 hover:text-slate-900 dark:border-white/10 dark:bg-white/5 dark:text-white/70 dark:hover:bg-white/10 dark:hover:text-white"
                  }`}
                >
                  <div className="text-xs font-semibold">{t.label}</div>
                  <div
                    className={`text-[10px] ${transport === t.id ? "text-emerald-700 dark:text-emerald-300/80" : "text-slate-400 dark:text-white/45"}`}
                  >
                    {t.desc}
                  </div>
                </button>
              ))}
            </div>
          </div>

          {transport !== "stdio" ? (
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
                Endpoint URL
              </label>
              <input
                type="url"
                required
                value={serverUrl}
                onChange={(e) => setServerUrl(e.target.value)}
                placeholder="http://localhost:8000/sse or https://mcp.domain.com"
                className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border px-3.5 py-2.5 font-mono text-sm text-xs text-slate-900 placeholder-slate-400 transition focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400 dark:focus:bg-white/[0.08] dark:focus:ring-emerald-400"
              />
            </div>
          ) : (
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
                  Command
                </label>
                <input
                  type="text"
                  value={command}
                  onChange={(e) => setCommand(e.target.value)}
                  placeholder="npx"
                  className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border px-3 py-2 font-mono text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400"
                />
              </div>
              <div className="col-span-2">
                <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
                  Arguments
                </label>
                <input
                  type="text"
                  value={args}
                  onChange={(e) => setArgs(e.target.value)}
                  placeholder="-y @modelcontextprotocol/server-postgres"
                  className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border px-3 py-2 font-mono text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400"
                />
              </div>
            </div>
          )}

          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label className="block text-xs font-semibold text-slate-700 dark:text-white/80">
                Authorization Token / API Key{" "}
                <span className="font-normal text-slate-400 dark:text-white/40">(Optional)</span>
              </label>
              <input
                type="text"
                value={authHeader}
                onChange={(e) => setAuthHeader(e.target.value)}
                title="Header name"
                placeholder="Header (e.g. Authorization)"
                className="border-glass-border bg-surface-1/90 w-32 rounded border px-2 py-0.5 text-right font-mono text-[10px] text-slate-700 focus:border-emerald-500 focus:outline-none dark:border-white/10 dark:bg-white/5 dark:text-white/70 dark:focus:border-emerald-400"
              />
            </div>
            <div className="relative">
              <Key className="absolute top-3 left-3 h-4 w-4 text-slate-400 dark:text-white/40" />
              <input
                type="password"
                value={authToken}
                onChange={(e) => setAuthToken(e.target.value)}
                placeholder="secret_..., bearer token, or API key"
                className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border py-2.5 pr-3.5 pl-9 font-mono text-sm text-xs text-slate-900 placeholder-slate-400 transition focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400 dark:focus:bg-white/[0.08] dark:focus:ring-emerald-400"
              />
            </div>
            <p className="mt-1 text-[11px] text-slate-500 dark:text-white/45">
              Stored securely in local SQLite database with AES-256 encryption.
            </p>
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-white/80">
              Description{" "}
              <span className="font-normal text-slate-400 dark:text-white/40">(Optional)</span>
            </label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="e.g. Postgres DB queries, customer records..."
              className="border-glass-border bg-surface-1/90 focus:bg-surface-0 w-full rounded-xl border px-3.5 py-2 text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none dark:border-white/15 dark:bg-white/5 dark:text-white dark:placeholder-white/30 dark:focus:border-emerald-400"
            />
          </div>

          <div className="border-glass-border flex items-center justify-end gap-2.5 border-t pt-3 dark:border-white/10">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="border-glass-border bg-surface-1 hover:bg-surface-2 rounded-xl border px-4 py-2 text-xs font-medium text-slate-700 transition hover:text-slate-900 dark:border-white/15 dark:bg-white/5 dark:text-white/70 dark:hover:bg-white/10 dark:hover:text-white"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-2 text-xs font-semibold text-slate-950 shadow-[0_0_15px_rgba(16,185,129,0.3)] transition hover:bg-emerald-400 active:scale-95 disabled:opacity-50"
            >
              {saving ? (
                <>
                  <AverQelLoader className="h-3.5 w-3.5 animate-spin" /> Connecting & Discovering...
                </>
              ) : (
                "Save & Connect Server"
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
