"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { createPortal } from "react-dom";
import { useEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent as ReactMouseEvent } from "react";
import {
  AlignLeft,
  ArrowDown,
  ArrowUp,
  Briefcase,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Copy,
  ClipboardPaste,
  Download,
  ExternalLink,
  FileCode,
  FileText,
  Folder,
  FolderTree,
  Globe,
  History,
  Layout,
  LayoutList,
  Plus,
  RefreshCw,
  SquareTerminal,
  X,
  GitBranch,
  Package,
  Sparkles,
  AlertTriangle,
  CheckCircle,
  Maximize2,
  Minimize2,
  LayoutGrid,
  Radio,
  Pencil,
  Trash2,
} from "lucide-react";

import DeepSpaceJobsPanel from "../panels/DeepSpaceJobsPanel";
import DeepSpaceMCPEventsPanel from "../panels/DeepSpaceMCPEventsPanel";
import DeepSpaceTrajectoryView from "../workspace/DeepSpaceTrajectoryView";
import DeepSpaceStartCards from "../cards/DeepSpaceStartCards";
import InlineDiffCommentTable from "../visuals/InlineDiffCommentTable";
import type { LineReviewComment } from "../../_lib/modules/review-comments";
import { fetchWithAuth } from "@/lib/api";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { readConversationWorkspace } from "../../_lib/workspace/workspace-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import {
  closeTerminal,
  copyWorkspaceEntry,
  deleteWorkspaceEntry,
  downloadWorkspaceFile,
  listTerminals,
  listTerminalShells,
  listWorkspaceTree,
  openTerminal,
  readWorkspaceFileForPreview,
  renameWorkspaceEntry,
} from "../../_lib/workspace/workspace-panel-api";
import type {
  TerminalSession,
  TerminalShell,
  TerminalShellOption,
  WorkspaceEntry,
  WorkspaceFile,
} from "../../_lib/workspace/workspace-panel-api";
import { positionFloatingMenu } from "../../_lib/modules/floating-menu-position";
import DeepSpaceTerminal from "../workspace/DeepSpaceTerminal";
import {
  clickBrowser,
  goBrowserBack,
  goBrowserForward,
  navigateBrowser,
  openBrowserSession,
  pressBrowserKey,
  reloadBrowser,
  scrollBrowser,
  syncBrowserStorageState,
  typeIntoBrowser,
} from "../../_lib/api/browser-api";
import type { BrowserPageState } from "../../_lib/api/browser-api";
import {
  SlotOutlet,
  SlotPanel,
  useModuleRegistry,
} from "@/app/dashboard/deepspace/_lib/modules/module-registry";
import { BUILTIN_PANEL_TAB_IDS } from "@/app/dashboard/deepspace/_lib/modules/builtin-modules";
import CodeBlock, {
  renderHighlightedLineTokens,
} from "../../../query/_components/blocks/CodeBlock";
import DeepSpaceMarkdownRenderer from "../visuals/DeepSpaceMarkdownRenderer";
import { LibraryPreview } from "../library/DeepSpaceLibraryPreview";
import {
  formatWorkspaceBytes,
  libraryFileKind,
  libraryKindSupportsPreview,
} from "../library/DeepSpaceLibraryFormats";
import type {
  AgentStep,
  DeepSpacePreviewRequest,
  StructuredBlock,
} from "../../_lib/streaming/deepspace-stream";

import {
  TAB_LABELS,
  nextTabId,
  LOOPBACK_HOSTS,
  MIN_PANEL_WIDTH,
  MAX_PANEL_WIDTH,
  DEFAULT_PANEL_WIDTH,
  PANEL_WIDTH_STORAGE_KEY,
  LEGACY_PANEL_WIDTH_STORAGE_KEY,
  MISSING_SESSION_MESSAGE,
  mergeWorkflowEvents,
  isRecord,
  nullableNumber,
  nullableString,
  fetchPanelJson,
  parseWorkflowRuns,
  parseTrajectory,
  parseDeliverables,
  errorMessage,
  isMissingSession,
  type DeepSpaceSidePanelTab,
  type OpenTab,
  type FileDiffMap,
  type DeepSpaceSidePanelProps,
  type WorkflowRun,
  type WorkflowEvent,
  type TrajectoryTool,
  type TrajectoryStep,
  type TrajectoryTurn,
  type TrajectoryData,
  type ChangedFile,
  type DeclaredDeliverable,
  type DeliverablesData,
} from "./side-panel-shared";

export function TrajectoryTab({ conversationId }: { conversationId: string | null }) {
  if (!conversationId) {
    return (
      <div className="flex h-full min-h-0 items-center justify-center px-3">
        <p className="text-muted-foreground text-[11px]">
          Open a conversation to see its trajectory.
        </p>
      </div>
    );
  }

  return <DeepSpaceTrajectoryView conversationId={conversationId} />;
}

/**
 * The deliverables (changed files & declared outputs) of one conversation.
 */
export function DeliverablesTab({
  conversationId,
  fileDiffs,
  onOpenFile,
}: {
  conversationId: string | null;
  fileDiffs?: FileDiffMap;
  onOpenFile?: (path: string) => void;
}) {
  const [data, setData] = useState<DeliverablesData>({
    changed_files: [],
    declared_deliverables: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [searchQuery, setSearchQuery] = useState("");
  const [copiedPath, setCopiedPath] = useState<string | null>(null);

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const result = await fetchPanelJson(
          `/deepspace/chats/${encodeURIComponent(conversationId)}/deliverables?limit=100`,
          "deliverables",
        );
        if (cancelled) return;
        setData(parseDeliverables(result));
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Deliverables could not be loaded.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshToken]);

  const copyToClipboard = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedPath(text);
      setTimeout(() => setCopiedPath(null), 2000);
    } catch {}
  };

  const query = searchQuery.trim().toLowerCase();
  const filteredChanged = (data.changed_files || []).filter(
    (f) => !query || f.path.toLowerCase().includes(query),
  );
  const filteredDeclared = (data.declared_deliverables || []).filter(
    (d) => !query || d.path.toLowerCase().includes(query),
  );

  const totalWrites = (data.changed_files || []).reduce((acc, f) => acc + (f.write_count || 1), 0);

  if (!conversationId) {
    return (
      <div className="text-muted-foreground flex h-full min-h-0 items-center justify-center p-4 text-[11px]">
        Open a conversation to see its deliverables.
      </div>
    );
  }

  return (
    <div className="bg-surface-0 text-foreground flex h-full min-h-0 flex-col font-sans dark:bg-neutral-950">
      {/* Header bar */}
      <div className="border-border-subtle bg-surface-1/70 flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2 text-xs backdrop-blur dark:bg-neutral-900/70">
        <div className="flex items-center gap-2">
          <div className="text-foreground flex items-center gap-1.5 text-[11px] font-semibold">
            <Package size={13} className="text-primary" />
            <span>Deliverables</span>
          </div>
          <span className="text-muted-foreground text-[10px]">
            ({(data.declared_deliverables || []).length} declared ·{" "}
            {(data.changed_files || []).length} modified · {totalWrites} writes)
          </span>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="search"
            placeholder="Filter files…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="border-border-subtle bg-surface-0 text-foreground placeholder:text-muted-foreground focus:border-primary h-6 w-32 rounded-md border px-2 text-[10px] focus:outline-none sm:w-44 dark:bg-neutral-900"
          />

          <button
            onClick={() => {
              setLoading(true);
              setError(null);
              setRefreshToken((value) => value + 1);
            }}
            disabled={loading}
            aria-label="Refresh deliverables"
            title="Refresh deliverables"
            className="border-border-subtle bg-surface-2/60 text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-md border p-1 transition"
          >
            {loading ? (
              <AverQelLoader size={12} className="text-primary" />
            ) : (
              <RefreshCw size={12} />
            )}
          </button>
        </div>
      </div>

      {error && (
        <div className="m-3 rounded-lg border border-rose-300/15 bg-rose-500/10 p-2.5 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* Body List */}
      <div className="custom-scrollbar min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        {loading && data.changed_files?.length === 0 && data.declared_deliverables?.length === 0 ? (
          <div className="text-muted-foreground flex h-48 items-center justify-center gap-2 text-xs">
            <AverQelLoader size={16} className="text-primary animate-spin" />
            <span>Inspecting delivered artifacts and modified files…</span>
          </div>
        ) : filteredChanged.length === 0 && filteredDeclared.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center gap-1 text-center">
            <Package size={24} className="text-muted-foreground/40" />
            <p className="text-foreground text-xs font-semibold">No Deliverables Yet</p>
            <p className="text-muted-foreground text-[11px]">
              {query
                ? `No files matching filter "${query}".`
                : "Files created, modified, or presented during the conversation will appear here."}
            </p>
          </div>
        ) : (
          <>
            {/* 1. Declared Deliverables Section */}
            {filteredDeclared.length > 0 && (
              <div>
                <div className="text-primary mb-2 flex items-center gap-1.5 text-[10px] font-bold tracking-[0.16em] uppercase">
                  <Sparkles size={12} />
                  <span>Final Delivered Artifacts</span>
                </div>
                <div className="space-y-1.5">
                  {filteredDeclared.map((deliverable) => {
                    const ext = deliverable.path.split(".").pop() || "";
                    const fileName = deliverable.path.split("/").pop() || deliverable.path;

                    return (
                      <div
                        key={deliverable.path}
                        className="border-primary/30 bg-primary/5 hover:bg-primary/10 flex items-center justify-between gap-2.5 rounded-lg border p-2.5 shadow-xs transition"
                      >
                        <button
                          type="button"
                          onClick={() => onOpenFile?.(deliverable.path)}
                          disabled={!onOpenFile}
                          className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-default"
                          title={onOpenFile ? `Preview ${deliverable.path} in sidebar` : undefined}
                        >
                          <div className="bg-primary/15 text-primary rounded-md p-1.5">
                            <Sparkles size={14} />
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="text-foreground truncate text-[12px] font-bold hover:underline">
                                {fileName}
                              </span>
                              {ext && (
                                <span className="bg-primary/20 py-0.2 text-primary rounded px-1 font-mono text-[9px] font-semibold uppercase">
                                  .{ext}
                                </span>
                              )}
                            </div>
                            <p className="text-muted-foreground truncate font-mono text-[10px]">
                              {deliverable.path}
                            </p>
                          </div>
                        </button>

                        <button
                          type="button"
                          onClick={() => copyToClipboard(deliverable.path)}
                          title="Copy file path"
                          className="border-border-subtle bg-surface-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-md border p-1.5 transition"
                        >
                          {copiedPath === deliverable.path ? (
                            <Check size={12} className="text-emerald-400" />
                          ) : (
                            <Copy size={12} />
                          )}
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* 2. Changed Files Section */}
            {filteredChanged.length > 0 && (
              <div>
                <div className="text-muted-foreground mb-2 flex items-center gap-1.5 text-[10px] font-bold tracking-[0.16em] uppercase">
                  <FileCode size={12} />
                  <span>Modified Files ({filteredChanged.length})</span>
                </div>
                <div className="space-y-1">
                  {filteredChanged.map((file) => {
                    const isCode =
                      /\.(ts|tsx|js|jsx|py|json|yml|yaml|css|html|go|rs|cpp|c|sh)$/i.test(
                        file.path,
                      );
                    const FileIcon = isCode ? FileCode : FileText;
                    const fileName = file.path.split("/").pop() || file.path;

                    const diff = fileDiffs?.[file.path];
                    return (
                      <div
                        key={file.path}
                        className="group border-border-subtle/80 bg-surface-1/40 hover:bg-surface-1 hover:border-border-subtle flex items-center justify-between gap-2.5 rounded-lg border p-2 text-xs transition"
                      >
                        <button
                          type="button"
                          onClick={() => onOpenFile?.(file.path)}
                          disabled={!onOpenFile}
                          className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-default"
                          title={onOpenFile ? `Open ${file.path} diff` : undefined}
                        >
                          <FileIcon size={13} className="text-muted-foreground shrink-0" />
                          <div className="min-w-0 flex-1">
                            <span className="text-foreground block truncate font-mono text-[11px] group-hover:underline">
                              {file.path}
                            </span>
                          </div>
                        </button>

                        <div className="flex shrink-0 items-center gap-2">
                          {diff ? (
                            <span className="font-mono text-[10px]">
                              <span className="text-emerald-400">+{diff.additions}</span>{" "}
                              <span className="text-rose-400">-{diff.deletions}</span>
                            </span>
                          ) : null}
                          <span className="bg-surface-2 text-muted-foreground border-border-subtle/60 rounded-full border px-1.5 py-0.5 font-mono text-[9px]">
                            {file.write_count} {file.write_count === 1 ? "write" : "writes"}
                          </span>
                          <button
                            type="button"
                            onClick={() => copyToClipboard(file.path)}
                            title="Copy file path"
                            className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 transition"
                          >
                            {copiedPath === file.path ? (
                              <Check size={11} className="text-emerald-400" />
                            ) : (
                              <Copy size={11} />
                            )}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
