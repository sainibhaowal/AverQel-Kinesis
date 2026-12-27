"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Cable,
  Cpu,
  Database,
  FileSearch,
  FileText,
  MessageSquare,
  Search,
  Settings,
  Sparkles,
  X,
} from "lucide-react";

import { useHotkeys } from "@/app/hooks/useHotkeys";
import { fetchWithAuth } from "@/lib/api";
import { listConnectors } from "@/lib/api/connectors";
import { listDocuments } from "@/lib/api/documents";
import { listMCPServers } from "@/lib/domain/mcp-api";
import { listProviders } from "@/lib/domain/providers-api";

export const OPEN_COMMAND_MENU_EVENT = "averqel:open-command-menu";

type CommandCategory =
  | "Navigation"
  | "DeepSpace Chats"
  | "Query Chats"
  | "Documents"
  | "Sources"
  | "Providers"
  | "MCP Servers"
  | "Settings";

interface CommandItem {
  id: string;
  label: string;
  subtitle?: string;
  category: CommandCategory;
  href: string;
  keywords?: string;
}

const STATIC_COMMANDS: CommandItem[] = [
  {
    id: "nav-deepspace",
    label: "DeepSpace Workspace",
    subtitle: "Agentic coding, terminal, browser & research workspace",
    category: "Navigation",
    href: "/dashboard/deepspace",
    keywords: "agent chat workspace terminal",
  },
  {
    id: "nav-query",
    label: "Grounded Query",
    subtitle: "Document-grounded Q&A, dataset analytics & web search",
    category: "Navigation",
    href: "/dashboard/query",
    keywords: "rag search ask documents",
  },
  {
    id: "nav-documents",
    label: "Documents Hub",
    subtitle: "Manage uploaded files, collections & sources",
    category: "Navigation",
    href: "/dashboard/documents",
    keywords: "files uploads sources library",
  },
  {
    id: "nav-mcp",
    label: "MCP Servers",
    subtitle: "Connected tools, Gmail, Calendar & external integrations",
    category: "Navigation",
    href: "/dashboard/mcp",
    keywords: "tools integrations connectors",
  },
  {
    id: "settings-general",
    label: "General Settings",
    subtitle: "Workspace preferences and account settings",
    category: "Settings",
    href: "/dashboard/settings",
    keywords: "preferences config",
  },
  {
    id: "settings-providers",
    label: "Model Providers",
    subtitle: "LLM, embedding, reranker & web search providers",
    category: "Settings",
    href: "/dashboard/settings/providers",
    keywords: "llm openai anthropic deepseek ollama web search",
  },
  {
    id: "settings-deepspace",
    label: "DeepSpace Settings",
    subtitle: "Tool allowlists, presets, approvals & runtime options",
    category: "Settings",
    href: "/dashboard/settings/deepspace",
    keywords: "agent presets tools sandbox",
  },
  {
    id: "settings-storage",
    label: "Storage & Local Data",
    subtitle: "Vector store, disk usage & local runtime storage",
    category: "Settings",
    href: "/dashboard/settings/storage",
    keywords: "disk cache sqlite",
  },
  {
    id: "settings-profile",
    label: "Profile & Security",
    subtitle: "Account profile, roles & authentication",
    category: "Settings",
    href: "/dashboard/settings/profile",
    keywords: "account password user",
  },
  {
    id: "settings-notifications",
    label: "Notifications",
    subtitle: "Alert preferences and notification channels",
    category: "Settings",
    href: "/dashboard/settings/notifications",
    keywords: "alerts email",
  },
  {
    id: "settings-plan",
    label: "Plan & Usage",
    subtitle: "Subscription tier and usage limits",
    category: "Settings",
    href: "/dashboard/settings/plan",
    keywords: "billing quota",
  },
];

function CategoryIcon({ category }: { category: CommandCategory }) {
  switch (category) {
    case "DeepSpace Chats":
      return <Sparkles className="h-4 w-4 text-cyan-500" />;
    case "Query Chats":
      return <MessageSquare className="h-4 w-4 text-indigo-500" />;
    case "Documents":
      return <FileText className="h-4 w-4 text-emerald-500" />;
    case "Sources":
      return <Database className="h-4 w-4 text-amber-500" />;
    case "Providers":
      return <Cpu className="h-4 w-4 text-purple-500" />;
    case "MCP Servers":
      return <Cable className="h-4 w-4 text-sky-500" />;
    case "Settings":
      return <Settings className="h-4 w-4 text-slate-500 dark:text-slate-400" />;
    case "Navigation":
    default:
      return <FileSearch className="text-primary h-4 w-4" />;
  }
}

export function openGlobalCommandMenu() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(OPEN_COMMAND_MENU_EVENT));
  }
}

export default function GlobalCommandMenu() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [dynamicItems, setDynamicItems] = useState<CommandItem[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const loadDynamicItems = useCallback(async () => {
    setLoading(true);
    try {
      const [dsRes, queryRes, docs, connectors, providers, mcpServers] = await Promise.all([
        fetchWithAuth("/deepspace/chats", { timeoutMs: 4000 })
          .then(async (res) => ((res as Response).ok ? (await (res as Response).json()).items : []))
          .catch(() => []),
        fetchWithAuth("/chats", { timeoutMs: 4000 })
          .then(async (res) => ((res as Response).ok ? (await (res as Response).json()).items : []))
          .catch(() => []),
        listDocuments().catch(() => []),
        listConnectors().catch(() => []),
        listProviders().catch(() => []),
        listMCPServers().catch(() => []),
      ]);

      const next: CommandItem[] = [];

      if (Array.isArray(dsRes)) {
        for (const chat of dsRes.slice(0, 20)) {
          if (!chat || typeof chat !== "object") continue;
          const id = String((chat as { id?: unknown }).id ?? "");
          const title = String((chat as { title?: unknown }).title ?? "Untitled DeepSpace Chat");
          if (!id) continue;
          next.push({
            id: `ds-chat-${id}`,
            label: title,
            subtitle: "DeepSpace conversation",
            category: "DeepSpace Chats",
            href: `/dashboard/deepspace?conversation=${encodeURIComponent(id)}`,
          });
        }
      }

      if (Array.isArray(queryRes)) {
        for (const chat of queryRes.slice(0, 20)) {
          if (!chat || typeof chat !== "object") continue;
          const id = String((chat as { id?: unknown }).id ?? "");
          const title = String((chat as { title?: unknown }).title ?? "Untitled Query Chat");
          if (!id) continue;
          next.push({
            id: `q-chat-${id}`,
            label: title,
            subtitle: "Query conversation",
            category: "Query Chats",
            href: `/dashboard/query`,
          });
        }
      }

      for (const doc of docs.slice(0, 30)) {
        next.push({
          id: `doc-${doc.document_id}`,
          label: doc.filename,
          subtitle: `Document · ${doc.content_type || "file"}`,
          category: "Documents",
          href: `/dashboard/query?docId=${encodeURIComponent(doc.document_id)}`,
          keywords: `${doc.content_type ?? ""} ${doc.status ?? ""}`,
        });
      }

      for (const conn of connectors.slice(0, 20)) {
        next.push({
          id: `conn-${conn.id}`,
          label: conn.name || conn.integration_id,
          subtitle: `Source · ${conn.status}`,
          category: "Sources",
          href: "/dashboard/documents",
          keywords: conn.integration_id,
        });
      }

      for (const provider of providers.slice(0, 20)) {
        next.push({
          id: `prov-${provider.id}`,
          label: provider.display_name || provider.provider_type,
          subtitle: `Provider · ${provider.provider_type}`,
          category: "Providers",
          href: "/dashboard/settings/providers",
          keywords: `${provider.provider_type} ${provider.default_chat_model ?? ""}`,
        });
      }

      for (const server of mcpServers.slice(0, 20)) {
        next.push({
          id: `mcp-${server.id}`,
          label: server.name,
          subtitle: `MCP Server · ${server.transport ?? "mcp"}`,
          category: "MCP Servers",
          href: "/dashboard/mcp",
          keywords: server.provider_slug ?? "",
        });
      }

      setDynamicItems(next);
    } finally {
      setLoading(false);
    }
  }, []);

  const openMenu = useCallback(() => {
    setOpen(true);
    setQuery("");
    setActiveIndex(0);
    void loadDynamicItems();
  }, [loadDynamicItems]);

  const hotkeys = useMemo(
    () => [
      {
        combo: { key: "k", ctrlOrCmd: true },
        handler: () => {
          setOpen((prev) => {
            if (!prev) {
              setQuery("");
              setActiveIndex(0);
              void loadDynamicItems();
              return true;
            }
            return false;
          });
        },
      },
    ],
    [loadDynamicItems],
  );
  useHotkeys(hotkeys);

  useEffect(() => {
    const onOpen = () => openMenu();
    window.addEventListener(OPEN_COMMAND_MENU_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_COMMAND_MENU_EVENT, onOpen);
  }, [openMenu]);

  useEffect(() => {
    if (open) {
      const timer = window.setTimeout(() => inputRef.current?.focus(), 10);
      return () => window.clearTimeout(timer);
    }
  }, [open]);

  const allItems = useMemo(() => [...STATIC_COMMANDS, ...dynamicItems], [dynamicItems]);

  const filteredItems = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return allItems.slice(0, 24);
    const terms = trimmed.split(/\s+/).filter(Boolean);
    return allItems
      .filter((item) => {
        const haystack =
          `${item.label} ${item.subtitle ?? ""} ${item.category} ${item.keywords ?? ""}`.toLowerCase();
        return terms.every((term) => haystack.includes(term));
      })
      .slice(0, 30);
  }, [allItems, query]);

  const handleSelect = useCallback(
    (item: CommandItem) => {
      setOpen(false);
      router.push(item.href);
    },
    [router],
  );

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => (filteredItems.length > 0 ? (prev + 1) % filteredItems.length : 0));
      return;
    }
    if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) =>
        filteredItems.length > 0 ? (prev - 1 + filteredItems.length) % filteredItems.length : 0,
      );
      return;
    }
    if (e.key === "Enter" && filteredItems[activeIndex]) {
      e.preventDefault();
      handleSelect(filteredItems[activeIndex]);
    }
  };

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Global Command Menu"
      className="fixed inset-0 z-[120] flex items-start justify-center bg-black/50 px-4 pt-[12vh] backdrop-blur-sm"
      onClick={() => setOpen(false)}
    >
      <div
        className="border-glass-border bg-surface-1 w-full max-w-xl overflow-hidden rounded-2xl border shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="border-glass-border flex items-center gap-3 border-b px-4 py-3">
          <Search className="text-muted-foreground h-4 w-4 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={handleKeyDown}
            placeholder="Jump to chats, documents, sources, providers, or settings..."
            className="text-foreground placeholder:text-muted-foreground w-full bg-transparent text-sm outline-none"
          />
          {loading && <span className="text-muted-foreground shrink-0 text-[11px]">Syncing…</span>}
          <button
            type="button"
            onClick={() => setOpen(false)}
            aria-label="Close command menu"
            className="text-muted-foreground hover:text-foreground rounded-lg p-1 transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[56vh] overflow-y-auto p-2">
          {filteredItems.length === 0 ? (
            <div className="text-muted-foreground py-8 text-center text-sm">
              No matching chats, files, sources, providers, or settings.
            </div>
          ) : (
            <ul className="space-y-0.5">
              {filteredItems.map((item, index) => {
                const active = index === activeIndex;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onMouseEnter={() => setActiveIndex(index)}
                      onClick={() => handleSelect(item)}
                      className={`flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left transition-colors ${
                        active
                          ? "bg-primary/12 text-foreground"
                          : "text-foreground/80 hover:bg-foreground/[0.04]"
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="bg-background/60 border-glass-border flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border">
                          <CategoryIcon category={item.category} />
                        </div>
                        <div className="min-w-0">
                          <div className="truncate text-sm font-semibold">{item.label}</div>
                          {item.subtitle && (
                            <div className="text-muted-foreground truncate text-xs">
                              {item.subtitle}
                            </div>
                          )}
                        </div>
                      </div>
                      <span className="text-muted-foreground shrink-0 rounded-md border border-black/10 px-2 py-0.5 text-[10px] font-medium dark:border-white/10">
                        {item.category}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="border-glass-border text-muted-foreground flex items-center justify-between border-t px-4 py-2 text-[11px]">
          <span>↑↓ to navigate · ↵ to open · Esc to close</span>
          <span className="font-mono">⌘K / Ctrl+K</span>
        </div>
      </div>
    </div>
  );
}
