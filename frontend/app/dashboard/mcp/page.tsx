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

import MCPMarketplaceCard, { MCPLogo } from "./_components/cards/MCPMarketplaceCard";
import MCPHealthStatus from "./_components/cards/MCPHealthStatus";
import MCPFilterSelect from "./_components/controls/MCPFilterSelect";
import MCPToggleSwitch from "./_components/controls/MCPToggleSwitch";
import MCPDetailDialog from "./_components/modals/MCPDetailDialog";
import ComposioConnectWarningModal from "./_components/modals/ComposioConnectWarningModal";
import toast from "react-hot-toast";
import { readMCPActiveContext } from "@/lib/domain/mcp-context";
import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { averqelConfirm } from "@/app/components/ui/overlays/AverQelDialogHost";

import {
  FALLBACK_CATEGORIES,
  PRESET_TEMPLATES,
  Chip,
  CustomServerCard,
  InstalledCard,
  Pagination,
  transportLabel,
  formatRelative,
  type MCPCategoryView,
  type PresetTemplate,
} from "./_components/modals/mcp-page-shared";
import { AddCustomServerModal } from "./_components/modals/AddCustomServerModal";
export type { MCPCategoryView, PresetTemplate };

export default function MCPDashboard() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const [tab, setTab] = useState<MCPCategoryView>("all");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [transport, setTransport] = useState("");
  const [official, setOfficial] = useState<boolean | null>(null);
  const [verified, setVerified] = useState<boolean | null>(null);
  const [authType, setAuthType] = useState("");
  const [trustStatus, setTrustStatus] = useState("");
  const [sort, setSort] = useState<NonNullable<MarketplaceQuery["sort"]>>("default");
  const [facets, setFacets] = useState<MCPMarketplaceFacets>({
    categories: [],
    transports: [],
    auth_types: [],
    trust_statuses: [],
  });
  const [items, setItems] = useState<MCPMarketplaceEntry[]>([]);
  const [installed, setInstalled] = useState<MCPConnection[]>([]);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [clientReady, setClientReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [callbackMessage, setCallbackMessage] = useState<string | null>(null);
  const [showAddModal, setShowAddModal] = useState(false);
  const [modalInitialPreset, setModalInitialPreset] = useState<PresetTemplate | null>(null);
  const [selectedDetailEntry, setSelectedDetailEntry] = useState<MCPMarketplaceEntry | null>(null);
  const [connectingEntryId, setConnectingEntryId] = useState<string | null>(null);
  const [composioItems, setComposioItems] = useState<MCPComposioToolkit[]>([]);
  const [composioNextCursor, setComposioNextCursor] = useState<string | null>(null);
  const [composioLoading, setComposioLoading] = useState(false);
  const [composioError, setComposioError] = useState<string | null>(null);
  const [connectingSlug, setConnectingSlug] = useState<string | null>(null);
  const [composioWarning, setComposioWarning] = useState<{
    entry: MCPMarketplaceEntry;
    server?: MCPConnection | null;
    message?: string | null;
  } | null>(null);

  // Compute transport parameter based on current tab
  const effectiveTransport = useMemo(() => {
    if (tab === "local") return "stdio";
    return transport;
  }, [tab, transport]);

  const query = useMemo(
    () => ({
      q,
      category,
      transport: effectiveTransport,
      official,
      verified,
      authType,
      trustStatus,
      sort,
      page,
    }),
    [q, category, effectiveTransport, official, verified, authType, trustStatus, sort, page],
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [marketplace, servers, facetData] = await Promise.all([
        getMarketplace(query),
        listMCPServers(),
        getMarketplaceFacets().catch(() => null),
      ]);
      setItems(marketplace.items || []);
      setTotal(marketplace.total || 0);
      setPages(Math.max(1, marketplace.pages || 1));
      setInstalled(servers || []);
      if (facetData) setFacets(facetData);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "MCP marketplace unavailable");
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    queueMicrotask(() => void load());
  }, [load]);

  useRealtimeEvents(() => {
    void load();
  }, ["mcp"]);

  useEffect(() => {
    queueMicrotask(() => setClientReady(true));
  }, []);

  const loadComposio = useCallback(async (cursor?: string) => {
    setComposioLoading(true);
    setComposioError(null);
    try {
      const pageData = await listComposioToolkits(48, cursor);
      setComposioItems((prev) =>
        cursor ? [...prev, ...(pageData.items || [])] : pageData.items || [],
      );
      setComposioNextCursor(pageData.next_cursor ?? null);
    } catch (reason) {
      setComposioError(reason instanceof Error ? reason.message : "Could not load Composio apps.");
    } finally {
      setComposioLoading(false);
    }
  }, []);

  useEffect(() => {
    if (tab === "composio" && composioItems.length === 0 && !composioLoading && !composioError) {
      queueMicrotask(() => {
        void loadComposio();
      });
    }
  }, [tab, composioItems.length, composioLoading, composioError, loadComposio]);

  const filteredComposioItems = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return composioItems;
    return composioItems.filter(
      (item) =>
        item.name.toLowerCase().includes(needle) ||
        item.slug.toLowerCase().includes(needle) ||
        (item.description || "").toLowerCase().includes(needle) ||
        item.categories.some((c) => c.toLowerCase().includes(needle)),
    );
  }, [composioItems, q]);

  useEffect(() => {
    const status = searchParams.get("mcp_status");
    const serverId = searchParams.get("server_id");
    if (!status) return;
    if (status === "connected" && serverId) {
      const context = readMCPActiveContext();
      const target = new URLSearchParams({ mcp_status: "connected" });
      if (context?.conversation_id) target.set("conversation_id", context.conversation_id);
      if (context?.deepspace_id) target.set("deepspace_id", context.deepspace_id);
      router.replace(
        `/dashboard/mcp/inspector/${encodeURIComponent(serverId)}?${target.toString()}`,
      );
      return;
    }
    queueMicrotask(() => {
      setTab("all");
      setCallbackMessage("MCP authorization did not complete.");
    });
    const url = new URL(window.location.href);
    url.searchParams.delete("mcp_status");
    url.searchParams.delete("server_id");
    window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
  }, [router, searchParams]);

  const connect = async (entry: MCPMarketplaceEntry) => {
    const confirmation = mcpStdioLaunchConfirmation(entry);
    if (entry.transport === "stdio") {
      if (!confirmation) {
        toast.error("This local MCP provider has no valid launch details.");
        return;
      }
      if (!(await averqelConfirm(confirmation))) return;
    }
    setConnectingEntryId(entry.id);
    setError(null);
    try {
      const result = await connectMarketplaceEntry(entry.id, {
        confirmLocalLaunch: entry.transport === "stdio",
      });
      if (result.authorization_url) {
        toast.success(`Redirecting to ${entry.name} authorization...`);
        window.location.assign(result.authorization_url);
        return;
      }
      if (result.setup_required) {
        setComposioWarning({
          entry,
          server: result.server,
          message: result.message,
        });
        toast(result.message || "Composio API key required for 1-click connect", {
          icon: "⚠️",
        });
        await load();
        return;
      }
      if (result.server?.id) {
        toast(
          result.server.status === "connected"
            ? `${entry.name} connection is ready.`
            : `${entry.name} is starting; tools appear after its live catalog is verified.`,
        );
        router.push(`/dashboard/mcp/inspector/${encodeURIComponent(result.server.id)}`);
      } else {
        setTab("installed");
        await load();
      }
    } catch (reason) {
      const msg = reason instanceof Error ? reason.message : `Unable to connect ${entry.name}`;
      setError(msg);
      toast.error(msg);
    } finally {
      setConnectingEntryId(null);
    }
  };

  const reconnect = async (server: MCPConnection) => {
    setConnectingEntryId(server.id);
    setError(null);
    try {
      // Composio-brokered apps authorize through Composio; every other remote
      // app uses the server's own OAuth provider profile.
      if ((server.provider_slug ?? "").startsWith("composio:")) {
        const result = await startComposioConnect(server.id);
        if (result.authorization_url) {
          window.location.assign(result.authorization_url);
          return;
        }
        toast.success(`${server.name} is already connected.`);
        await load();
        return;
      }
      const result = await startMCPServerOAuth(server.id);
      if (result.authorization_url) {
        window.location.assign(result.authorization_url);
      }
    } catch (reason) {
      const msg = reason instanceof Error ? reason.message : "Unable to reconnect provider.";
      setError(msg);
      toast.error(msg);
    } finally {
      setConnectingEntryId(null);
    }
  };

  const handleToggle = async (server: MCPConnection) => {
    const updated = !server.enabled;
    // Optimistic UI toggle
    setInstalled((prev) => prev.map((s) => (s.id === server.id ? { ...s, enabled: updated } : s)));
    try {
      await toggleMCPServer(server.id);
    } catch (reason) {
      // Rollback on error
      setInstalled((prev) =>
        prev.map((s) => (s.id === server.id ? { ...s, enabled: server.enabled } : s)),
      );
      setError(reason instanceof Error ? reason.message : "Failed to toggle server state");
    }
  };

  const clearFilters = () => {
    setPage(1);
    setCategory("");
    setTransport("");
    setOfficial(null);
    setVerified(null);
    setAuthType("");
    setTrustStatus("");
    setSort("default");
  };

  const openPresetModal = (preset: PresetTemplate) => {
    setModalInitialPreset(preset);
    setShowAddModal(true);
  };

  const openBlankModal = () => {
    setModalInitialPreset(null);
    setShowAddModal(true);
  };

  // Filter items based on active category view
  const displayItems = useMemo(() => {
    if (tab === "remote") {
      return items.filter((entry) => entry.transport !== "stdio");
    }
    if (tab === "local") {
      return items.filter((entry) => entry.transport === "stdio");
    }
    return items;
  }, [items, tab]);

  // Filter user-added custom servers
  const customServers = useMemo(() => {
    return installed.filter(
      (server) =>
        server.provider_slug?.startsWith("custom-") ||
        server.config?.source === "custom-remote" ||
        !server.registry_entry_id,
    );
  }, [installed]);

  const categoryTabs = useMemo(
    () => [
      {
        id: "all" as const,
        label: "All Connectors",
        icon: PlugZap,
      },
      {
        id: "composio" as const,
        label: "Composio Apps",
        icon: Sparkles,
        badge: composioItems.length > 0 ? composioItems.length : undefined,
      },
      {
        id: "remote" as const,
        label: "Remote MCP",
        icon: Globe,
      },
      {
        id: "local" as const,
        label: "Local MCP (Stdio)",
        icon: Cpu,
      },
      {
        id: "custom" as const,
        label: "Self-Added / Custom",
        icon: Sparkles,
        badge: customServers.length > 0 ? customServers.length : undefined,
      },
      {
        id: "installed" as const,
        label: "Installed",
        icon: Server,
        badge: installed.length,
      },
    ],
    [composioItems.length, customServers.length, installed.length],
  );

  const categories = facets.categories.length ? facets.categories : FALLBACK_CATEGORIES;

  return (
    <main className="mcp-theme-scope w-full min-w-0 space-y-7 pb-12">
      <header className="space-y-6">
        <DashboardSectionHeader
          title="MCP Marketplace"
          subtitle="APPROVED CONNECTORS, LOCAL TOOLS & CUSTOM SERVERS"
          icon={PlugZap}
          accentClassName="bg-emerald-500 text-emerald-400"
          accentGlowClassName="shadow-[0_0_18px_rgba(16,185,129,0.35)]"
          actions={
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={openBlankModal}
                className="flex items-center gap-1.5 rounded-xl border border-emerald-700/20 bg-emerald-600 px-4 py-2 text-xs font-bold text-white shadow-xs transition-all hover:bg-emerald-700 hover:shadow-sm active:scale-95 dark:bg-emerald-500 dark:font-extrabold dark:text-slate-950 dark:shadow-[0_0_15px_rgba(16,185,129,0.3)] dark:hover:bg-emerald-400"
              >
                <Plus className="h-4 w-4" /> Add Custom Server
              </button>
            </div>
          }
        />

        {/* Category Navigation Bar */}
        <div className="border-glass-border flex flex-wrap items-center justify-between gap-3 border-b pb-3 dark:border-white/10">
          <div
            aria-label="MCP connector categories"
            className="relative flex flex-wrap items-center gap-1 rounded-2xl border border-slate-300/80 bg-slate-100 p-1 shadow-inner dark:border-white/10 dark:bg-slate-950/80"
          >
            {categoryTabs.map((item) => {
              const isSelected = tab === item.id;
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => {
                    setTab(item.id);
                    setPage(1);
                  }}
                  className={`mcp-category-tab-btn relative flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs transition-colors duration-200 outline-none select-none ${
                    isSelected
                      ? "font-bold text-emerald-950 dark:text-emerald-100"
                      : "font-semibold text-slate-700 hover:text-slate-950 dark:text-white/70 dark:hover:text-white"
                  }`}
                >
                  {isSelected && (
                    <motion.div
                      layoutId="mcp-category-slider-pill"
                      className="absolute inset-0 rounded-xl border border-slate-300/90 bg-white shadow-sm dark:border-emerald-400/35 dark:bg-emerald-500/20 dark:shadow-[0_0_15px_rgba(16,185,129,0.25)]"
                      transition={{ type: "spring", stiffness: 450, damping: 32 }}
                    />
                  )}
                  <span className="relative z-10 flex items-center gap-2">
                    <Icon
                      className={`h-3.5 w-3.5 transition-colors duration-200 ${
                        isSelected
                          ? "text-emerald-600 dark:text-emerald-400"
                          : "text-slate-500 group-hover:text-slate-700 dark:text-white/50 dark:group-hover:text-white/80"
                      }`}
                    />
                    <span>{item.label}</span>
                    {item.badge !== undefined && (
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-extrabold transition-colors duration-200 ${
                          isSelected
                            ? "bg-emerald-600 text-white shadow-2xs dark:border dark:border-emerald-400/40 dark:bg-emerald-400/30 dark:text-emerald-200"
                            : "bg-slate-300 text-slate-800 dark:bg-white/15 dark:text-white/80"
                        }`}
                      >
                        ({item.badge})
                      </span>
                    )}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs font-medium text-slate-500 dark:text-white/50">
              {tab === "installed"
                ? `${installed.length} connections active`
                : tab === "custom"
                  ? `${customServers.length} custom servers`
                  : `${total.toLocaleString("en-US")} connectors available`}
            </span>
          </div>
        </div>

        {/* Filter bar (displayed on marketplace, remote, and local tabs) */}
        {tab !== "installed" && tab !== "custom" && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <label className="mcp-marketplace-search min-w-[240px] flex-1">
                <Search className="mcp-marketplace-search-icon" aria-hidden="true" />
                <input
                  className="mcp-marketplace-search-input"
                  aria-label="Search providers and tools"
                  placeholder="Search providers and tools..."
                  value={q}
                  onChange={(event) => {
                    setPage(1);
                    setQ(event.target.value);
                  }}
                />
              </label>

              {tab === "all" && (
                <MCPFilterSelect
                  label="All transports"
                  value={transport}
                  options={[
                    { value: "", label: "All transports" },
                    ...facets.transports.map((item) => ({
                      value: item,
                      label: transportLabel(item),
                    })),
                  ]}
                  onChange={(value) => {
                    setPage(1);
                    setTransport(value);
                  }}
                />
              )}

              <MCPFilterSelect
                label="Filter by"
                value={authType ? `auth:${authType}` : trustStatus ? `trust:${trustStatus}` : ""}
                options={[
                  { value: "", label: "Filter by" },
                  ...facets.auth_types.map((item) => ({ value: `auth:${item}`, label: item })),
                  ...facets.trust_statuses.map((item) => ({ value: `trust:${item}`, label: item })),
                ]}
                onChange={(value) => {
                  setPage(1);
                  setAuthType(value.startsWith("auth:") ? value.slice(5) : "");
                  setTrustStatus(value.startsWith("trust:") ? value.slice(6) : "");
                }}
              />

              <MCPFilterSelect
                label="Sort by"
                value={sort}
                options={[
                  { value: "default", label: "Sort by" },
                  { value: "popular", label: "Popular" },
                  { value: "trending", label: "Trending" },
                  { value: "new", label: "New" },
                  { value: "alphabetical", label: "Alphabetical" },
                ]}
                onChange={(value) => {
                  setPage(1);
                  setSort(value as NonNullable<MarketplaceQuery["sort"]>);
                }}
              />

              <Chip
                label="Verified"
                active={verified === true}
                onClick={() => {
                  setPage(1);
                  setVerified(verified === true ? null : true);
                }}
              />

              <Chip
                label="Official"
                active={official === true}
                onClick={() => {
                  setPage(1);
                  setOfficial(official === true ? null : true);
                }}
              />

              <button
                type="button"
                aria-label="More filters"
                className="flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-800 shadow-2xs transition-all hover:border-slate-400 hover:bg-slate-100 dark:border-white/15 dark:bg-slate-900/60 dark:text-slate-200 dark:hover:bg-white/10"
                onClick={() => setFiltersOpen((open) => !open)}
              >
                <span>{filtersOpen ? "▾" : "▸"}</span> Categories
              </button>
            </div>

            {filtersOpen && (
              <div className="space-y-3 rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm dark:border-white/10 dark:bg-slate-900/40">
                <div className="flex flex-wrap gap-2">
                  <Chip
                    label="All"
                    active={!category}
                    onClick={() => {
                      setPage(1);
                      setCategory("");
                    }}
                  />
                  {categories.map((item) => (
                    <Chip
                      key={item}
                      label={item}
                      active={category === item}
                      onClick={() => {
                        setPage(1);
                        setCategory(item);
                      }}
                    />
                  ))}
                  <button
                    type="button"
                    className="rounded-full border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 shadow-2xs transition hover:bg-slate-100 hover:text-slate-950 dark:border-white/15 dark:bg-white/5 dark:text-slate-300 dark:hover:bg-white/10 dark:hover:text-white"
                    onClick={clearFilters}
                  >
                    Clear filters
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </header>

      {error && (
        <div
          className="flex items-center justify-between rounded-xl border border-red-500/30 bg-red-500/10 p-3.5 text-sm text-red-200"
          role="alert"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-red-300 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {callbackMessage && (
        <div
          className="flex items-center justify-between rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-sm text-emerald-100"
          role="status"
        >
          <span>{callbackMessage}</span>
          <button
            type="button"
            onClick={() => setCallbackMessage(null)}
            className="text-emerald-300 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* VIEW: Self-Added / Custom MCP Servers */}
      {tab === "composio" && (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                Composio App Toolkits
              </h2>
              <p className="text-xs text-slate-600 dark:text-white/60">
                1-click connect to Composio apps using your encrypted API key.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadComposio()}
              disabled={composioLoading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 transition hover:bg-slate-100 disabled:opacity-50 dark:border-white/15 dark:bg-white/5 dark:text-white dark:hover:bg-white/10"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${composioLoading ? "animate-spin" : ""}`} />
              Refresh Apps
            </button>
          </div>

          {composioError ? (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-xs text-red-700 dark:text-red-200">
              {composioError}
            </div>
          ) : null}

          {composioLoading && composioItems.length === 0 ? (
            <div className="flex items-center justify-center py-12">
              <AverQelLoader size={24} className="animate-spin text-emerald-500" />
            </div>
          ) : filteredComposioItems.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-300 p-8 text-center text-xs text-slate-500 dark:border-white/15 dark:text-white/50">
              No Composio apps matched your search.
            </div>
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {filteredComposioItems.map((tk) => (
                  <div
                    key={tk.slug}
                    className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs transition hover:border-emerald-500/50 dark:border-white/10 dark:bg-white/[0.03]"
                  >
                    <div className="space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-2.5">
                          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-slate-200/80 bg-white/80 p-1.5 dark:border-white/10 dark:bg-white/5">
                            <MCPLogo
                              entry={{
                                name: tk.name,
                                provider_slug: tk.slug,
                                trusted_logo_key: tk.slug,
                                logo_url:
                                  tk.logo_url || `https://logos.composio.dev/api/${tk.slug}`,
                              }}
                              size={28}
                            />
                          </div>
                          <h3 className="truncate text-sm font-bold text-slate-900 dark:text-white">
                            {tk.name}
                          </h3>
                        </div>
                        <span className="shrink-0 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
                          {tk.tool_count} tools
                        </span>
                      </div>
                      {tk.categories.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {tk.categories.slice(0, 3).map((cat) => (
                            <span
                              key={cat}
                              className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600 dark:bg-white/10 dark:text-white/70"
                            >
                              {cat}
                            </span>
                          ))}
                        </div>
                      ) : null}
                      {tk.description ? (
                        <p className="line-clamp-2 text-xs text-slate-600 dark:text-white/60">
                          {tk.description}
                        </p>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      disabled={connectingSlug === tk.slug}
                      onClick={async () => {
                        setConnectingSlug(tk.slug);
                        try {
                          const res = await connectComposioToolkit(tk.slug);
                          if (res.authorization_url) {
                            window.open(res.authorization_url, "_blank", "noopener,noreferrer");
                          }
                          setCallbackMessage(`Connected ${tk.name} via Composio.`);
                          await load();
                        } catch (err) {
                          setError(
                            err instanceof Error ? err.message : `Could not connect ${tk.name}.`,
                          );
                        } finally {
                          setConnectingSlug(null);
                        }
                      }}
                      className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-3 py-2 text-xs font-bold text-white transition hover:bg-emerald-700 disabled:opacity-50 dark:bg-emerald-500 dark:text-slate-950 dark:hover:bg-emerald-400"
                    >
                      {connectingSlug === tk.slug ? (
                        <AverQelLoader size={13} className="animate-spin" />
                      ) : (
                        <ExternalLink className="h-3.5 w-3.5" />
                      )}
                      Connect
                    </button>
                  </div>
                ))}
              </div>
              {composioNextCursor ? (
                <div className="flex justify-center pt-2">
                  <button
                    type="button"
                    disabled={composioLoading}
                    onClick={() => void loadComposio(composioNextCursor)}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 transition hover:bg-slate-100 disabled:opacity-50 dark:border-white/15 dark:bg-white/5 dark:text-white dark:hover:bg-white/10"
                  >
                    {composioLoading ? "Loading…" : "Load more apps"}
                  </button>
                </div>
              ) : null}
            </>
          )}
        </section>
      )}

      {tab === "custom" && (
        <section className="space-y-8">
          {/* Quick-add preset template strip */}
          <div className="space-y-5 rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm dark:border-white/10 dark:bg-slate-900/60 dark:shadow-xl">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2.5">
                  <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-600 font-bold text-white shadow-xs dark:bg-emerald-500 dark:text-slate-950">
                    <Sparkles className="h-4 w-4" />
                  </span>
                  <h2 className="text-lg font-bold text-slate-950 dark:text-white">
                    Add Any Custom MCP Server You Want
                  </h2>
                </div>
                <p className="mt-1 text-xs text-slate-600 dark:text-white/60">
                  Connect local stdio command-line tools or custom SSE/HTTP endpoints directly to
                  DeepSpace with 1-click presets or manual configuration.
                </p>
              </div>
              <button
                type="button"
                onClick={openBlankModal}
                className="flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-bold text-white shadow-xs transition-all hover:bg-emerald-700 hover:shadow-sm active:scale-95 dark:bg-emerald-500 dark:font-extrabold dark:text-slate-950 dark:shadow-[0_0_15px_rgba(16,185,129,0.3)] dark:hover:bg-emerald-400"
              >
                <Plus className="h-4 w-4" /> Custom Configuration
              </button>
            </div>

            {/* Presets Grid */}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {PRESET_TEMPLATES.map((preset) => (
                <div
                  key={preset.id}
                  className="group relative flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/90 p-4 transition-all hover:border-emerald-500/60 hover:bg-white hover:shadow-md dark:border-white/10 dark:bg-white/[0.04] dark:hover:border-emerald-400/50 dark:hover:bg-white/[0.07] dark:hover:shadow-[0_4px_20px_rgba(0,0,0,0.4)]"
                >
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-2xl">{preset.icon}</span>
                      <span className="rounded-full border border-slate-300 bg-white px-2.5 py-0.5 font-mono text-[10px] font-bold text-slate-800 shadow-2xs dark:border-white/15 dark:bg-white/10 dark:text-slate-200">
                        {preset.badge}
                      </span>
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-slate-950 transition-colors group-hover:text-emerald-600 dark:text-white dark:group-hover:text-emerald-300">
                        {preset.name}
                      </h3>
                      <p className="mt-1 line-clamp-2 font-mono text-[11px] text-slate-600 dark:text-white/50">
                        {preset.description}
                      </p>
                    </div>
                  </div>
                  <div className="mt-4 border-t border-slate-200 pt-3 dark:border-white/10">
                    <button
                      type="button"
                      onClick={() => openPresetModal(preset)}
                      className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-emerald-600 py-2 text-xs font-bold text-white shadow-xs transition-all hover:bg-emerald-700 hover:shadow-sm active:scale-95 dark:bg-emerald-500 dark:font-extrabold dark:text-slate-950 dark:shadow-[0_0_12px_rgba(16,185,129,0.25)] dark:hover:bg-emerald-400"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Use Template
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* User's custom installed servers list */}
          <div className="space-y-4">
            <h3 className="text-sm font-semibold text-slate-900 dark:text-white/80">
              Your Custom Added Servers ({customServers.length})
            </h3>

            {customServers.length === 0 ? (
              <div className="border-glass-border bg-surface-0/60 space-y-3 rounded-2xl border p-8 text-center dark:border-white/10 dark:bg-white/[0.02]">
                <Terminal className="mx-auto h-8 w-8 text-slate-400 dark:text-white/30" />
                <p className="text-sm text-slate-600 dark:text-white/60">
                  No custom MCP servers added yet. Click one of the templates above or add your own!
                </p>
                <button
                  type="button"
                  onClick={openBlankModal}
                  className="border-glass-border bg-surface-1 hover:bg-surface-2 inline-flex items-center gap-2 rounded-xl border px-4 py-2 text-xs font-semibold text-slate-800 transition dark:border-white/15 dark:bg-white/5 dark:text-white dark:hover:bg-white/10"
                >
                  <Plus className="h-4 w-4" /> Add Stdio or SSE Server
                </button>
              </div>
            ) : (
              <div className="grid gap-4 lg:grid-cols-2">
                {customServers.map((server) => (
                  <CustomServerCard
                    key={server.id}
                    server={server}
                    clientReady={clientReady}
                    onToggle={handleToggle}
                    onRefresh={async () => {
                      await refreshMCPServer(server.id);
                      await load();
                    }}
                    onDisconnect={async () => {
                      if (await averqelConfirm(`Disconnect custom server "${server.name}"?`)) {
                        await deleteMCPServer(server.id);
                        await load();
                      }
                    }}
                  />
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {/* VIEW: Installed Connections */}
      {tab === "installed" && (
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-xs text-white/50">
              Manage your active MCP connections and toggle their availability for DeepSpace models.
            </p>
            <button
              type="button"
              onClick={openBlankModal}
              className="flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-semibold text-emerald-300 transition hover:bg-emerald-500/20"
            >
              <Plus className="h-3.5 w-3.5" /> Add Custom Server
            </button>
          </div>

          {installed.length === 0 ? (
            <div className="space-y-3 rounded-2xl border border-white/10 bg-white/[0.02] p-8 text-center">
              <PlugZap className="mx-auto h-8 w-8 text-white/30" />
              <p className="text-sm text-white/60">
                No MCP connections yet. Connect one from the marketplace or add a custom server.
              </p>
              <button
                type="button"
                onClick={() => setTab("all")}
                className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2 text-xs font-semibold text-white transition hover:bg-white/15"
              >
                Browse Marketplace
              </button>
            </div>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
              {installed.map((server) => (
                <InstalledCard
                  key={server.id}
                  server={server}
                  clientReady={clientReady}
                  onToggle={handleToggle}
                  onRefresh={async () => {
                    await refreshMCPServer(server.id);
                    await load();
                  }}
                  onDisconnect={async () => {
                    if (await averqelConfirm(`Disconnect MCP connection "${server.name}"?`)) {
                      await deleteMCPServer(server.id);
                      await load();
                    }
                  }}
                />
              ))}
            </div>
          )}
        </section>
      )}

      {/* VIEW: Marketplace Grid (All, Remote, Local) */}
      {tab !== "installed" && tab !== "custom" && (
        <section className="space-y-6">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-600 dark:text-white/60">
              <AverQelLoader className="h-5 w-5 animate-spin text-emerald-500 dark:text-emerald-400" />
              Loading MCP marketplace connectors...
            </div>
          ) : displayItems.length === 0 ? (
            <div className="space-y-3 rounded-2xl border border-white/10 p-8 text-center">
              <p className="text-sm text-white/55">No connectors match these filters.</p>
              <button
                type="button"
                onClick={clearFilters}
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 px-3.5 py-1.5 text-xs text-white/70 transition hover:bg-white/10"
              >
                Clear all filters
              </button>
            </div>
          ) : (
            <div className="grid items-stretch gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {displayItems.map((entry) => {
                const connectedServer = installed.find(
                  (server) =>
                    server.registry_entry_id === entry.id ||
                    (server.provider_slug && server.provider_slug === entry.provider_slug),
                );
                return (
                  <MCPMarketplaceCard
                    key={entry.id}
                    entry={entry}
                    connectedServer={connectedServer}
                    isConnecting={connectingEntryId === entry.id}
                    onConnect={(value) => void connect(value)}
                    onView={(value) => setSelectedDetailEntry(value)}
                    onToggle={handleToggle}
                    onManage={(server) => {
                      const entryForServer = items.find(
                        (i) =>
                          i.id === server.registry_entry_id ||
                          (server.provider_slug && i.provider_slug === server.provider_slug),
                      );
                      if (entryForServer) {
                        setSelectedDetailEntry(entryForServer);
                      } else {
                        router.push(`/dashboard/mcp/inspector/${encodeURIComponent(server.id)}`);
                      }
                    }}
                    onReconnect={(server) => {
                      void reconnect(server);
                    }}
                  />
                );
              })}
            </div>
          )}

          <Pagination
            page={page}
            hasNext={page < pages}
            onPrevious={() => setPage(Math.max(1, page - 1))}
            onNext={() => setPage(page + 1)}
          />
        </section>
      )}

      {showAddModal && (
        <AddCustomServerModal
          key={modalInitialPreset?.id ?? "manual"}
          initialPreset={modalInitialPreset}
          onClose={() => {
            setShowAddModal(false);
            setModalInitialPreset(null);
          }}
          onCreated={async () => {
            setTab("custom");
            await load();
          }}
        />
      )}

      {selectedDetailEntry && (
        <MCPDetailDialog
          entry={selectedDetailEntry}
          connectedServer={installed.find(
            (server) =>
              server.registry_entry_id === selectedDetailEntry.id ||
              (server.provider_slug && server.provider_slug === selectedDetailEntry.provider_slug),
          )}
          connecting={connectingEntryId === selectedDetailEntry.id}
          onClose={() => setSelectedDetailEntry(null)}
          onConnect={async (entry) => {
            setConnectingEntryId(entry.id);
            try {
              await connect(entry);
            } finally {
              setConnectingEntryId(null);
            }
          }}
          onReconnect={async (server) => {
            await reconnect(server);
          }}
        />
      )}

      <ComposioConnectWarningModal
        isOpen={Boolean(composioWarning)}
        onClose={() => setComposioWarning(null)}
        entry={composioWarning?.entry ?? null}
        server={composioWarning?.server}
        message={composioWarning?.message}
      />
    </main>
  );
}
