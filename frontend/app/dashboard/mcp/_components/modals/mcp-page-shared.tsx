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

export const FALLBACK_CATEGORIES = [
  "Productivity",
  "Development",
  "Communication",
  "Files",
  "Knowledge",
  "Finance",
  "Marketing",
];

export type MCPCategoryView = "all" | "composio" | "remote" | "local" | "custom" | "installed";

export interface PresetTemplate {
  id: string;
  name: string;
  badge: string;
  transport: "stdio" | "sse" | "streamable_http";
  command?: string;
  args?: string;
  serverUrl?: string;
  description: string;
  icon: string;
  highlights: string[];
}

export const PRESET_TEMPLATES: PresetTemplate[] = [
  {
    id: "postgres",
    name: "PostgreSQL Database",
    badge: "Local Stdio",
    transport: "stdio",
    command: "npx",
    args: "-y @modelcontextprotocol/server-postgres",
    serverUrl: "",
    description: "Custom stdio command: npx -y @modelcontextprotocol/server-postgres",
    icon: "🐘",
    highlights: ["Table introspection", "SQL queries", "Schema analysis"],
  },
  {
    id: "local-sse",
    name: "Local SSE Server",
    badge: "Custom SSE",
    transport: "sse",
    command: "",
    args: "",
    serverUrl: "http://localhost:8000/sse",
    description: "Custom SSE/HTTP endpoint: http://localhost:8000/sse",
    icon: "⚡",
    highlights: ["Realtime SSE events", "Port 8000 endpoint", "Direct tools"],
  },
  {
    id: "filesystem",
    name: "Local Filesystem",
    badge: "Local Stdio",
    transport: "stdio",
    command: "npx",
    args: "-y @modelcontextprotocol/server-filesystem .",
    serverUrl: "",
    description: "Custom stdio command: npx -y @modelcontextprotocol/server-filesystem",
    icon: "📁",
    highlights: ["Read / write files", "Directory listing", "Project sandboxing"],
  },
  {
    id: "remote-http",
    name: "Remote Streamable HTTP",
    badge: "Streamable HTTP",
    transport: "streamable_http",
    command: "",
    args: "",
    serverUrl: "http://localhost:3000/mcp",
    description: "Custom HTTP POST endpoint for streamable MCP server",
    icon: "🌐",
    highlights: ["Streamable JSON-RPC", "Custom API auth", "Cloud endpoint"],
  },
];

export function Chip({
  label,
  active,
  onClick,
}: {
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className={`rounded-full border px-3.5 py-1.5 text-xs transition-all active:scale-95 ${
        active
          ? "border-emerald-600 bg-emerald-600 font-bold text-white shadow-xs hover:bg-emerald-700 dark:border-emerald-400 dark:bg-emerald-500 dark:font-extrabold dark:text-slate-950 dark:shadow-[0_0_12px_rgba(16,185,129,0.3)]"
          : "border-slate-300 bg-white font-bold text-slate-800 shadow-2xs hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-slate-900/60 dark:text-slate-200 dark:hover:bg-white/10"
      }`}
      onClick={onClick}
    >
      {label}
    </button>
  );
}

export function CustomServerCard({
  server,
  clientReady,
  onToggle,
  onRefresh,
  onDisconnect,
}: {
  server: MCPConnection;
  clientReady: boolean;
  onToggle: (server: MCPConnection) => Promise<void>;
  onRefresh: () => Promise<void>;
  onDisconnect: () => Promise<void>;
}) {
  const [copied, setCopied] = useState(false);
  const config = server.config || {};
  const isStdio = server.transport === "stdio";
  const cmdLine = isStdio
    ? `${config.command || "npx"} ${(config.args || []).join(" ")}`.trim()
    : config.server_url || "";

  const copyCmd = () => {
    if (!cmdLine) return;
    void navigator.clipboard.writeText(cmdLine);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const statusTone =
    server.status === "connected"
      ? "text-emerald-900 bg-emerald-100 border-emerald-400 font-bold dark:text-emerald-300 dark:bg-emerald-500/20 dark:border-emerald-400/40"
      : server.status === "failed"
        ? "text-red-900 bg-red-100 border-red-400 font-bold dark:text-red-300 dark:bg-red-500/20 dark:border-red-400/40"
        : "text-amber-950 bg-amber-100 border-amber-400 font-bold dark:text-amber-300 dark:bg-amber-500/20 dark:border-amber-400/40";

  return (
    <article className="mcp-installed-card space-y-4 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-sm transition hover:border-emerald-500/50 dark:border-white/10 dark:bg-slate-900/60 dark:shadow-lg dark:hover:border-emerald-400/30">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <h3 className="text-base font-bold text-slate-950 dark:text-white">{server.name}</h3>
            <span className="rounded-full border border-emerald-400 bg-emerald-50 px-2.5 py-0.5 text-[10px] font-bold text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300">
              Custom {transportLabel(server.transport)}
            </span>
          </div>
          <p className="text-xs text-slate-600 dark:text-white/50">
            {Number(config.mcp_catalog_tool_count || 0)} tools registered
            {clientReady && config.mcp_catalog_last_sync_at
              ? ` · Refreshed ${formatRelative(config.mcp_catalog_last_sync_at)}`
              : ""}
          </p>
        </div>

        {/* Toggle Switch */}
        <div className="flex items-center gap-2.5">
          <MCPToggleSwitch
            checked={Boolean(server.enabled)}
            onChange={() => void onToggle(server)}
            label={server.enabled ? "Active" : "Disabled"}
            title={
              server.enabled ? "Active in DeepSpace. Click to disable." : "Paused. Click to enable."
            }
          />
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${statusTone}`}
          >
            {server.status}
          </span>
        </div>
      </div>

      {/* Command / Endpoint display box */}
      {cmdLine && (
        <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-100 px-3 py-2 font-mono text-xs text-slate-800 dark:border-white/10 dark:bg-black/40 dark:text-white/80">
          <span className="mr-2 truncate text-[11px] font-bold text-emerald-800 dark:text-emerald-300">
            {cmdLine}
          </span>
          <button
            type="button"
            onClick={copyCmd}
            title="Copy command"
            className="shrink-0 rounded p-1 text-slate-600 transition hover:bg-slate-200 hover:text-slate-950 dark:text-white/50 dark:hover:bg-white/10 dark:hover:text-white"
          >
            {copied ? (
              <Check className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
            ) : (
              <Copy className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      )}

      <div className="flex items-center justify-between gap-2 border-t border-slate-200 pt-2 dark:border-white/10">
        <div className="flex items-center gap-2">
          <a
            href={`/dashboard/mcp/inspector/${encodeURIComponent(server.id)}`}
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 shadow-2xs transition hover:border-slate-400 hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-white/5 dark:text-white/80 dark:hover:bg-white/10"
          >
            Manage Tools
          </a>
          <button
            type="button"
            className="flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 shadow-2xs transition hover:border-slate-400 hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-white/5 dark:text-white/80 dark:hover:bg-white/10"
            onClick={() => void onRefresh()}
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        </div>
        <button
          type="button"
          className="flex items-center gap-1 rounded-xl border border-red-300 bg-red-50 px-3 py-1.5 text-xs font-bold text-red-700 shadow-2xs transition hover:border-red-400 hover:bg-red-100 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300 dark:hover:bg-red-500/20"
          onClick={() => void onDisconnect()}
        >
          <Trash2 className="h-3 w-3" /> Disconnect
        </button>
      </div>
    </article>
  );
}

export function InstalledCard({
  server,
  clientReady,
  onToggle,
  onRefresh,
  onDisconnect,
}: {
  server: MCPConnection;
  clientReady: boolean;
  onToggle: (server: MCPConnection) => Promise<void>;
  onRefresh: () => Promise<void>;
  onDisconnect: () => Promise<void>;
}) {
  const config = server.config || {};
  const statusTone =
    server.status === "connected"
      ? "text-emerald-900 bg-emerald-100 border-emerald-400 font-bold dark:text-emerald-300 dark:bg-emerald-500/20 dark:border-emerald-400/40"
      : server.status === "failed"
        ? "text-red-900 bg-red-100 border-red-400 font-bold dark:text-red-300 dark:bg-red-500/20 dark:border-red-400/40"
        : "text-amber-950 bg-amber-100 border-amber-400 font-bold dark:text-amber-300 dark:bg-amber-500/20 dark:border-amber-400/40";

  return (
    <article className="mcp-installed-card space-y-4 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-sm transition hover:border-emerald-500/50 dark:border-white/10 dark:bg-white/[0.04]">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-slate-950 dark:text-white">{server.name}</h2>
          <p className="mt-1 text-sm text-slate-700 dark:text-white/60">
            {transportLabel(server.transport)} ·{" "}
            {server.config?.oauth_mode === "none" ? "Anonymous" : "OAuth"} ·{" "}
            {Number(config.mcp_catalog_tool_count || 0)} tools
          </p>
          <p className="mt-1 text-xs text-slate-500 dark:text-white/45">
            Catalog revision {server.catalog_revision || 0}
            {clientReady && config.mcp_catalog_last_sync_at
              ? ` · Last refreshed ${formatRelative(config.mcp_catalog_last_sync_at)}`
              : ""}
          </p>
          {server.account_identity?.email && (
            <p className="mt-2 text-sm font-semibold text-slate-900 dark:text-white/75">
              Connected account: {server.account_identity.email}
            </p>
          )}
        </div>

        {/* Status + Toggle Switch */}
        <div className="flex flex-col items-end gap-2">
          <MCPToggleSwitch
            checked={Boolean(server.enabled)}
            onChange={() => void onToggle(server)}
            label={server.enabled ? "Active" : "Disabled"}
            title={
              server.enabled ? "Active in DeepSpace. Click to disable." : "Paused. Click to enable."
            }
          />
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${statusTone}`}
          >
            {server.status}
          </span>
        </div>
      </div>

      <div>
        <MCPHealthStatus
          health={{
            status: server.status === "connected" ? "healthy" : server.status,
            last_checked_at: config.mcp_catalog_last_sync_at,
          }}
          compact
        />
      </div>

      <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-2 dark:border-white/10">
        <a
          href={`/dashboard/mcp/inspector/${encodeURIComponent(server.id)}`}
          className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-800 shadow-2xs transition hover:border-slate-400 hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-white/5 dark:text-white/80 dark:hover:bg-white/10"
        >
          Manage connection
        </a>
        <button
          type="button"
          className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-bold text-slate-800 shadow-2xs transition hover:border-slate-400 hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-white/5 dark:text-white/80 dark:hover:bg-white/10"
          onClick={() => void onRefresh()}
        >
          Refresh catalog
        </button>
        <button
          type="button"
          className="rounded-xl border border-red-300 bg-red-50 px-4 py-2 text-sm font-bold text-red-700 shadow-2xs transition hover:border-red-400 hover:bg-red-100 dark:border-red-500/40 dark:bg-red-500/10 dark:text-red-300 dark:hover:bg-red-500/20"
          onClick={() => void onDisconnect()}
        >
          Disconnect
        </button>
      </div>
    </article>
  );
}

export function Pagination({
  page,
  hasNext,
  onPrevious,
  onNext,
}: {
  page: number;
  hasNext: boolean;
  onPrevious: () => void;
  onNext: () => void;
}) {
  return (
    <div className="flex items-center justify-end gap-2">
      <button
        type="button"
        disabled={page <= 1}
        onClick={onPrevious}
        className="rounded-xl border border-white/10 px-3 py-2 text-xs text-white/70 transition hover:bg-white/5 disabled:opacity-30"
      >
        Previous
      </button>
      <span className="text-xs text-white/45">Page {page}</span>
      <button
        type="button"
        disabled={!hasNext}
        onClick={onNext}
        className="rounded-xl border border-white/10 px-3 py-2 text-xs text-white/70 transition hover:bg-white/5 disabled:opacity-30"
      >
        Next
      </button>
    </div>
  );
}

export function transportLabel(value?: string | null): string {
  switch (value) {
    case "streamable_http":
      return "Remote HTTP";
    case "sse":
      return "Remote SSE";
    case "stdio":
      return "Local Stdio";
    case "ssh":
      return "Remote SSH";
    default:
      return value ? value.replaceAll("_", " ") : "Remote";
  }
}

export function formatRelative(value?: string | null): string {
  if (!value) return "unknown";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown";
  const days = Math.round((date.getTime() - Date.now()) / 86400000);
  return new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(days, "day");
}
