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

export function WorkflowsTab({ conversationId }: { conversationId: string | null }) {
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [statusFilter, setStatusFilter] = useState<"all" | "completed" | "running" | "failed">(
    "all",
  );
  const [expandedId, setExpandedId] = useState<string | number | null>(null);
  const [copiedId, setCopiedId] = useState<string | number | null>(null);
  const [cancellingId, setCancellingId] = useState<string | number | null>(null);
  const runsRef = useRef<WorkflowRun[]>([]);

  useEffect(() => {
    runsRef.current = runs;
  }, [runs]);

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await fetchPanelJson(
          `/deepspace/chats/${encodeURIComponent(conversationId)}/workflow-runs?limit=50`,
          "workflow runs",
        );
        if (cancelled) return;
        const snapshot = parseWorkflowRuns(data);
        setRuns((current) =>
          snapshot.map((run) => {
            const live = current.find((item) => String(item.run_id) === String(run.run_id));
            if (!live) return run;
            return {
              ...run,
              events: mergeWorkflowEvents(run.events, live.events),
            };
          }),
        );
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Workflow runs could not be loaded.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshToken]);

  useRealtimeEvents(
    (event) => {
      if (event.resource !== "workflow-runs") return;
      const id = event.data?.run_id;
      if (typeof id !== "string") return;
      const sequence = event.data?.sequence;
      const eventType = event.data?.event_type;
      const payload = isRecord(event.data?.payload) ? event.data.payload : null;
      const known = runsRef.current.some((run) => String(run.run_id) === id);
      setRuns((current) =>
        current.map((run) => {
          if (String(run.run_id) !== id) return run;
          const events =
            typeof sequence === "number" && typeof eventType === "string"
              ? mergeWorkflowEvents(run.events, [
                  {
                    sequence,
                    type: eventType,
                    payload: payload ?? {},
                    created_at: typeof event.occurred_at === "string" ? event.occurred_at : null,
                  },
                ])
              : run.events;
          return {
            ...run,
            status: typeof event.data?.status === "string" ? event.data.status : run.status,
            current_phase:
              typeof event.data?.current_phase === "string"
                ? event.data.current_phase
                : run.current_phase,
            stop_reason:
              typeof event.data?.stop_reason === "string"
                ? event.data.stop_reason
                : run.stop_reason,
            agents_spawned:
              typeof event.data?.agents_spawned === "number"
                ? event.data.agents_spawned
                : run.agents_spawned,
            events,
          };
        }),
      );
      // A run the panel has not seen yet still has to be picked up, so the
      // snapshot is re-read only when the live event names an unknown run.
      if (!known) setRefreshToken((value) => value + 1);
    },
    ["workflow-runs"],
  );

  useEffect(() => {
    if (
      !conversationId ||
      !runs.some((run) => ["queued", "running", "cancelling"].includes(run.status))
    )
      return;
    const timer = window.setInterval(() => setRefreshToken((value) => value + 1), 5000);
    return () => window.clearInterval(timer);
  }, [conversationId, runs]);

  const cancelRun = async (runId: string | number) => {
    if (!conversationId) return;
    setCancellingId(runId);
    try {
      const response = await fetchWithAuth(
        `/deepspace/chats/${encodeURIComponent(conversationId)}/workflow-runs/${encodeURIComponent(String(runId))}/cancel`,
        { method: "POST" },
      );
      if (!response.ok) throw new Error(`Failed to cancel workflow (${response.status})`);
      setRefreshToken((value) => value + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Workflow cancellation failed.");
    } finally {
      setCancellingId(null);
    }
  };

  const copyToClipboard = async (text: string, id: string | number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {}
  };

  const filteredRuns = runs.filter((r) => {
    if (statusFilter === "all") return true;
    return r.status === statusFilter;
  });

  if (!conversationId) {
    return (
      <div className="text-muted-foreground flex h-full min-h-0 items-center justify-center p-4 text-[11px]">
        Open a conversation to see its workflow orchestration runs.
      </div>
    );
  }

  return (
    <div className="bg-surface-0 text-foreground flex h-full min-h-0 flex-col font-sans dark:bg-neutral-950">
      {/* Header bar */}
      <div className="border-border-subtle bg-surface-1/70 flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2 text-xs backdrop-blur dark:bg-neutral-900/70">
        <div className="flex items-center gap-2">
          <div className="text-foreground flex items-center gap-1.5 text-[11px] font-semibold">
            <GitBranch size={13} className="text-primary" />
            <span>Workflow Runs</span>
          </div>
          <span className="text-muted-foreground text-[10px]">({runs.length} runs)</span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className="border-border-subtle bg-surface-2/60 flex items-center rounded-lg border p-0.5 text-[10px]">
            {(["all", "completed", "running", "failed"] as const).map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setStatusFilter(s)}
                className={`rounded px-1.5 py-0.5 capitalize transition ${
                  statusFilter === s
                    ? "bg-primary text-primary-foreground font-semibold shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {s}
              </button>
            ))}
          </div>

          <button
            onClick={() => {
              setLoading(true);
              setError(null);
              setRefreshToken((value) => value + 1);
            }}
            disabled={loading}
            aria-label="Refresh workflow runs"
            title="Refresh runs"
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

      {/* Runs List */}
      <div className="custom-scrollbar min-h-0 flex-1 overflow-y-auto p-3">
        {loading && runs.length === 0 ? (
          <div className="text-muted-foreground flex h-48 items-center justify-center gap-2 text-xs">
            <AverQelLoader size={16} className="text-primary animate-spin" />
            <span>Loading workflow runs…</span>
          </div>
        ) : filteredRuns.length === 0 ? (
          <div className="flex h-48 flex-col items-center justify-center gap-1 text-center">
            <GitBranch size={24} className="text-muted-foreground/40" />
            <p className="text-foreground text-xs font-semibold">No Workflow Runs</p>
            <p className="text-muted-foreground text-[11px]">
              {statusFilter === "all"
                ? "Fan-out delegations and multi-step pipeline scripts will appear here."
                : `No runs currently matching status "${statusFilter}".`}
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            {filteredRuns.map((run) => {
              const isExpanded = expandedId === run.run_id;
              const isRunning = ["queued", "running", "cancelling"].includes(run.status);
              const isCompleted = run.status === "completed";
              const isFailed = run.status === "failed";

              let badgeColor = "border-amber-500/30 bg-amber-500/10 text-amber-400";
              if (isCompleted)
                badgeColor = "border-emerald-500/30 bg-emerald-500/10 text-emerald-400";
              else if (isFailed) badgeColor = "border-rose-500/30 bg-rose-500/10 text-rose-400";
              else if (isRunning) badgeColor = "border-cyan-500/30 bg-cyan-500/10 text-cyan-400";

              return (
                <div
                  key={run.run_id}
                  className="border-border-subtle/80 bg-surface-1/40 hover:bg-surface-1/70 rounded-lg border transition dark:bg-neutral-900/40"
                >
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => setExpandedId(isExpanded ? null : run.run_id)}
                    className="flex cursor-pointer items-center justify-between gap-2.5 p-2.5 text-left"
                  >
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <div className="bg-surface-2 text-muted-foreground rounded-md p-1">
                        <GitBranch size={13} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="text-foreground truncate text-[11px] font-semibold">
                            {run.workflow}
                          </span>
                          <span className="text-muted-foreground/70 truncate font-mono text-[10px]">
                            #{run.run_id}
                          </span>
                        </div>
                        <div className="text-muted-foreground mt-0.5 truncate text-[10px]">
                          {run.started_at
                            ? `Started ${new Date(run.started_at).toLocaleTimeString()}`
                            : "Pending"}
                          {run.completed_at &&
                            ` → ${new Date(run.completed_at).toLocaleTimeString()}`}
                        </div>
                        {run.current_phase && (
                          <div className="mt-0.5 truncate text-[10px] text-cyan-400">
                            Phase: {run.current_phase}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[9px] font-semibold capitalize ${badgeColor}`}
                      >
                        {isCompleted && <CheckCircle size={10} />}
                        {isFailed && <AlertTriangle size={10} />}
                        {isRunning && <AverQelLoader size={10} className="animate-spin" />}
                        <span>{run.status}</span>
                      </span>
                      <div className="text-muted-foreground/60">
                        {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      </div>
                    </div>
                  </div>

                  {isExpanded && (
                    <div className="border-border-subtle/70 bg-surface-0/60 border-t p-3 text-xs dark:bg-neutral-950/60">
                      <div className="border-border-subtle/50 text-muted-foreground mb-2 flex items-center justify-between border-b pb-2 text-[10px]">
                        <span>
                          Run ID:{" "}
                          <strong className="text-foreground font-mono">{run.run_id}</strong>
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            copyToClipboard(String(run.run_id), run.run_id);
                          }}
                          className="bg-surface-2 hover:text-foreground inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] transition"
                        >
                          {copiedId === run.run_id ? (
                            <>
                              <Check size={10} className="text-emerald-400" />
                              <span>Copied</span>
                            </>
                          ) : (
                            <>
                              <Copy size={10} />
                              <span>Copy ID</span>
                            </>
                          )}
                        </button>
                      </div>

                      <div className="text-muted-foreground mb-1 grid grid-cols-2 gap-2 text-[10px]">
                        {run.started_at && (
                          <div>
                            <span className="block text-[9px] font-semibold uppercase">
                              Started:
                            </span>
                            <span className="text-foreground">
                              {new Date(run.started_at).toLocaleString()}
                            </span>
                          </div>
                        )}
                        {run.completed_at && (
                          <div>
                            <span className="block text-[9px] font-semibold uppercase">
                              Completed:
                            </span>
                            <span className="text-foreground">
                              {new Date(run.completed_at).toLocaleString()}
                            </span>
                          </div>
                        )}
                        <div>
                          <span className="block text-[9px] font-semibold uppercase">Agents:</span>
                          <span className="text-foreground">{run.agents_spawned}</span>
                        </div>
                        {run.mode && (
                          <div>
                            <span className="block text-[9px] font-semibold uppercase">Mode:</span>
                            <span className="text-foreground">{run.mode}</span>
                          </div>
                        )}
                      </div>
                      {run.output && (
                        <div className="mb-2">
                          <span className="text-muted-foreground block text-[9px] font-semibold uppercase">
                            Result
                          </span>
                          <pre className="border-border-subtle/50 bg-surface-2/40 mt-1 max-h-40 overflow-auto rounded border p-2 text-[10px] whitespace-pre-wrap">
                            {run.output}
                          </pre>
                        </div>
                      )}
                      {run.stop_reason && (
                        <div className="text-muted-foreground mb-2 text-[10px]">
                          Stop reason: <span className="text-foreground">{run.stop_reason}</span>
                        </div>
                      )}
                      {run.error && (
                        <div className="mb-2 rounded border border-rose-500/20 bg-rose-500/10 p-2 text-[10px] text-rose-200">
                          {run.error}
                        </div>
                      )}
                      {isRunning && (
                        <button
                          type="button"
                          onClick={(event) => {
                            event.stopPropagation();
                            void cancelRun(run.run_id);
                          }}
                          disabled={cancellingId === run.run_id}
                          className="mb-2 inline-flex items-center gap-1 rounded border border-rose-500/30 px-2 py-1 text-[10px] text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
                        >
                          <X size={10} />{" "}
                          {cancellingId === run.run_id ? "Cancelling…" : "Stop workflow"}
                        </button>
                      )}
                      {run.events.length > 0 && (
                        <div className="border-border-subtle/50 bg-surface-2/40 max-h-40 space-y-1 overflow-y-auto rounded border p-2 text-[10px]">
                          {run.events.slice(-40).map((event) => (
                            <div key={`${run.run_id}-${event.sequence}`} className="flex gap-2">
                              <span className="text-muted-foreground shrink-0 font-mono">
                                {event.sequence}
                              </span>
                              <span className="shrink-0 text-cyan-400">
                                {event.type.replace("workflow/", "")}
                              </span>
                              <span className="text-foreground/80 min-w-0 break-words">
                                {typeof event.payload.message === "string"
                                  ? event.payload.message
                                  : typeof event.payload.title === "string"
                                    ? event.payload.title
                                    : ""}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * The trajectory (timing ledger) of one conversation.
 */
