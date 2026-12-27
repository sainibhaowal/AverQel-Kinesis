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

/** The tools the side panel offers next to the DeepSpace chat. */
export type DeepSpaceSidePanelTab =
  | "start"
  | "files"
  | "terminal"
  | "browser"
  | "jobs"
  | "workflows"
  | "trajectory"
  | "deliverables"
  | "mcp_events";

/** One open tab instance inside the side panel. */
export interface OpenTab {
  /** Stable id for this tab instance. */
  id: string;
  /** The kind of tab (files, terminal, browser, …). */
  type: DeepSpaceSidePanelTab | "file" | "preview";
  /** Human-readable label shown on the tab. */
  label: string;
  /** Loaded file content for a review tab. */
  file?: WorkspaceFile;
  /** Virtual unsaved file or visual preview payload for a preview tab. */
  preview?: DeepSpacePreviewRequest;
  /** Conversation workspace directory, used only by the verified host-app API. */
  workspaceRoot?: string;
  /** Whether a file review tab should start on the unified diff view. */
  preferDiff?: boolean;
  /** Whether this terminal tab should create a new PTY session on mount. */
  startTerminal?: boolean;
}

export type FileDiffMap = Record<string, NonNullable<AgentStep["diffStats"]>>;

/** Props for the DeepSpaceSidePanel component. */
export interface DeepSpaceSidePanelProps {
  /** The conversation whose workspace, terminals, and browser preview are shown. */
  conversationId: string | null;
  /** The workspace in force for the conversation. */
  workspace?: Workspace | null;
  /** Whether the panel is visible. The panel renders nothing while it is closed. */
  open: boolean;
  /** Called when the user closes the panel. */
  onClose: () => void;
  /** The tab shown when the panel opens. Defaults to the Start tab. */
  initialTab?: DeepSpaceSidePanelTab;
  /** The tab the panel shows. A change moves the panel to that tab. */
  tab?: DeepSpaceSidePanelTab;
  /** Called when the user picks another tab. */
  onTabChange?: (tab: DeepSpaceSidePanelTab) => void;
  /** The shell a new terminal session runs under when the tab opens. */
  terminalShell?: TerminalShell;
  /** Whether the terminal tab opens a session of its own when it appears. */
  startTerminal?: boolean;
  /** Per-path diffs captured during the active conversation. */
  fileDiffs?: FileDiffMap;
  /** Imperative request to open a specific file review/diff tab. */
  requestedFileDiff?: { path: string; seq: number; preferDiff?: boolean } | null;
  /** Imperative request to open an in-memory file or visual preview tab. */
  requestedPreview?: DeepSpacePreviewRequest | null;
  /** Persist edits made to a visual opened in the side-panel preview. */
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  /** Save a visual opened in the side-panel preview to the private Library. */
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  /** Inline line-range review comments attached to the composer. */
  reviewComments?: LineReviewComment[];
  /** Add a new inline line-range review comment to the composer. */
  onAddReviewComment?: (comment: Omit<LineReviewComment, "id">) => void;
}

export const TAB_LABELS: Record<DeepSpaceSidePanelTab, string> = {
  start: "Start",
  files: "Files",
  terminal: "Terminal",
  browser: "Browser",
  jobs: "Jobs",
  workflows: "Workflows",
  trajectory: "Trajectory",
  deliverables: "Deliverables",
  mcp_events: "MCP Events",
};

let nextTabInstance = 0;
export function nextTabId(): string {
  nextTabInstance += 1;
  return `side-panel-tab-${nextTabInstance}`;
}

export const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "::1"]);
export const MIN_PANEL_WIDTH = 22; // 22rem minimum
export const MAX_PANEL_WIDTH = 64; // 64rem maximum
export const DEFAULT_PANEL_WIDTH = 36; // 36rem gives file and tool surfaces room to breathe
export const PANEL_WIDTH_STORAGE_KEY = "averqel_deepspace_side_panel_width_v2";
export const LEGACY_PANEL_WIDTH_STORAGE_KEY = "averqel_deepspace_side_panel_width";

/** The message the server sends when a conversation holds no browser session. */
export const MISSING_SESSION_MESSAGE = "No such browser session.";

export type WorkflowRun = {
  run_id: string | number;
  workflow: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  current_phase: string | null;
  stop_reason: string | null;
  error: string | null;
  events: WorkflowEvent[];
  /** The durable job's id, which differs from the run id only for legacy rows. */
  job_id: string | null;
  /** Whether the run came from a document or from an inline script. */
  mode: string | null;
  /** Whether a cancellation was requested for the run. */
  cancel_requested: boolean;
  /** How many child agents the run started. */
  agents_spawned: number;
  /** The run's final value, when it completed. */
  result: Record<string, unknown> | null;
  /** The run's final value rendered as text, when it completed. */
  output: string | null;
  /** When the run was created. */
  created_at: string | null;
};

export type WorkflowEvent = {
  sequence: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string | null;
};

/**
 * Merge a server snapshot with the events already shown, so an event that
 * arrived over the realtime stream is not dropped by a later poll.
 */
export function mergeWorkflowEvents(
  snapshot: WorkflowEvent[],
  live: WorkflowEvent[],
): WorkflowEvent[] {
  const merged = new Map<number, WorkflowEvent>();
  for (const event of snapshot) merged.set(event.sequence, event);
  for (const event of live) {
    const existing = merged.get(event.sequence);
    if (!existing) {
      merged.set(event.sequence, event);
      continue;
    }
    merged.set(event.sequence, {
      ...existing,
      ...event,
      payload: { ...existing.payload, ...event.payload },
    });
  }
  return [...merged.values()].sort((left, right) => left.sequence - right.sequence);
}

export type TrajectoryTool = {
  tool_name: string;
  status: string;
  duration_ms: number | null;
};

export type TrajectoryStep = {
  step: number;
  duration_ms: number | null;
  tools: TrajectoryTool[];
};

export type TrajectoryTurn = {
  turn: number;
  duration_ms: number | null;
  steps: TrajectoryStep[];
};

export type TrajectoryData = {
  turns: TrajectoryTurn[];
};

export type ChangedFile = {
  path: string;
  write_count: number;
};

export type DeclaredDeliverable = {
  path: string;
};

export type DeliverablesData = {
  changed_files: ChangedFile[];
  declared_deliverables: DeclaredDeliverable[];
};

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function nullableNumber(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

export function nullableString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

export async function fetchPanelJson(endpoint: string, label: string): Promise<unknown> {
  const response = await fetchWithAuth(endpoint, { method: "GET" });
  if (typeof response.text !== "function") {
    if (!response.ok) throw new Error(`Failed to load ${label} (${response.status})`);
    return response.json();
  }
  const body = await response.text();
  if (!response.ok) {
    throw new Error(`Failed to load ${label} (${response.status})`);
  }
  if (!body.trim()) return null;
  try {
    return JSON.parse(body) as unknown;
  } catch {
    throw new Error(
      `${label} returned an invalid response. Restart the DeepSpace API and try again.`,
    );
  }
}

export function parseWorkflowRuns(payload: unknown): WorkflowRun[] {
  if (!Array.isArray(payload)) throw new Error("Workflow runs response was invalid");
  return payload.flatMap((item): WorkflowRun[] => {
    if (!isRecord(item)) return [];
    if (
      (typeof item.run_id !== "string" && typeof item.run_id !== "number") ||
      typeof item.workflow !== "string" ||
      typeof item.status !== "string"
    ) {
      return [];
    }
    return [
      {
        run_id: item.run_id,
        workflow: item.workflow,
        status: item.status,
        started_at: nullableString(item.started_at),
        completed_at: nullableString(item.completed_at),
        current_phase: nullableString(item.current_phase),
        stop_reason: nullableString(item.stop_reason),
        error: nullableString(item.error),
        job_id: nullableString(item.job_id),
        mode: nullableString(item.mode),
        cancel_requested: item.cancel_requested === true,
        agents_spawned: typeof item.agents_spawned === "number" ? item.agents_spawned : 0,
        result: isRecord(item.result) ? item.result : null,
        output: nullableString(item.output),
        created_at: nullableString(item.created_at),
        events: Array.isArray(item.events)
          ? item.events.flatMap((event): WorkflowEvent[] => {
              if (
                !isRecord(event) ||
                typeof event.sequence !== "number" ||
                typeof event.type !== "string"
              )
                return [];
              return [
                {
                  sequence: event.sequence,
                  type: event.type,
                  payload: isRecord(event.payload) ? event.payload : {},
                  created_at: nullableString(event.created_at),
                },
              ];
            })
          : [],
      },
    ];
  });
}

export function parseTrajectory(payload: unknown): TrajectoryData {
  if (!isRecord(payload) || !Array.isArray(payload.turns)) {
    throw new Error("Trajectory response was invalid");
  }

  const turns = payload.turns.flatMap((turn): TrajectoryTurn[] => {
    if (!isRecord(turn) || typeof turn.turn !== "number") return [];
    const steps = Array.isArray(turn.steps)
      ? turn.steps.flatMap((step): TrajectoryStep[] => {
          if (!isRecord(step) || typeof step.step !== "number") return [];
          const tools = Array.isArray(step.tools)
            ? step.tools.flatMap((tool): TrajectoryTool[] => {
                if (
                  !isRecord(tool) ||
                  typeof tool.tool_name !== "string" ||
                  typeof tool.status !== "string"
                ) {
                  return [];
                }
                return [
                  {
                    tool_name: tool.tool_name,
                    status: tool.status,
                    duration_ms: nullableNumber(tool.duration_ms),
                  },
                ];
              })
            : [];
          return [
            {
              step: step.step,
              duration_ms: nullableNumber(step.duration_ms),
              tools,
            },
          ];
        })
      : [];
    return [
      {
        turn: turn.turn,
        duration_ms: nullableNumber(turn.duration_ms),
        steps,
      },
    ];
  });
  return { turns };
}

export function parseDeliverables(payload: unknown): DeliverablesData {
  if (!isRecord(payload)) throw new Error("Deliverables response was invalid");
  const changedFiles = Array.isArray(payload.changed_files)
    ? payload.changed_files.flatMap((file): ChangedFile[] => {
        if (!isRecord(file) || typeof file.path !== "string") return [];
        return [
          {
            path: file.path,
            write_count: typeof file.write_count === "number" ? file.write_count : 0,
          },
        ];
      })
    : [];
  const declaredDeliverables = Array.isArray(payload.declared_deliverables)
    ? payload.declared_deliverables.flatMap((deliverable): DeclaredDeliverable[] => {
        if (!isRecord(deliverable) || typeof deliverable.path !== "string") return [];
        return [{ path: deliverable.path }];
      })
    : [];
  return { changed_files: changedFiles, declared_deliverables: declaredDeliverables };
}

/**
 * Read the message of a failed request for the panel's error states.
 */
export function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

/**
 * Whether a failed request says that the conversation holds no session.
 *
 * The idle sweep closes a session nobody uses, so the panel meets this
 * answer when the user comes back to a tab that has been open a while.
 */
export function isMissingSession(cause: unknown): boolean {
  return errorMessage(cause, "") === MISSING_SESSION_MESSAGE;
}
