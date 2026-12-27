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

export function PreviewPanelTab({
  preview,
  onVisualBlockChange,
  onSaveVisualArtifact,
  onPreviewContentChange,
  reviewComments,
  onAddReviewComment,
}: {
  preview: DeepSpacePreviewRequest;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  onPreviewContentChange?: (content: string) => void;
  reviewComments?: LineReviewComment[];
  onAddReviewComment?: (comment: Omit<LineReviewComment, "id">) => void;
}) {
  const [previewContent, setPreviewContent] = useState(preview.content);
  const latestVisualBlockRef = useRef<StructuredBlock | null>(null);
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setPreviewContent(preview.content), [preview.content]);
  const isRichVisual =
    preview.kind === "diagram" ||
    preview.kind === "chart" ||
    preview.kind === "graph" ||
    preview.kind === "card" ||
    preview.kind === "gallery" ||
    preview.kind === "html";
  const hasDiff = Boolean(preview.diffStats?.diffLines?.length);
  const [mode, setMode] = useState<"preview" | "diff" | "code">(
    isRichVisual ? "preview" : hasDiff ? "diff" : "code",
  );
  const lang = preview.language ?? (preview.path?.split(".").pop()?.toLowerCase() || "typescript");
  const persistVisualBlock = async (messageId: string, block: StructuredBlock) => {
    const saved = await onVisualBlockChange?.(messageId, block);
    if (saved !== false) {
      latestVisualBlockRef.current = block;
      const payload = (block as StructuredBlock & { raw_payload?: unknown }).raw_payload;
      let nextContent =
        typeof payload === "string" && payload.trim() ? payload : JSON.stringify(block, null, 2);
      if (block.type === "chart" && typeof payload === "string") {
        try {
          const parsedPayload: unknown = JSON.parse(payload);
          if (isRecord(parsedPayload)) {
            nextContent = JSON.stringify(
              {
                ...parsedPayload,
                id: block.id,
                block_id: block.id,
                type: block.type,
                revision: Number((block as { revision?: number }).revision ?? 0),
                schema_version: Number((block as { schema_version?: number }).schema_version ?? 1),
              },
              null,
              2,
            );
          }
        } catch {
          // Keep the raw visual payload; the renderer still provides its source view.
        }
      }
      setPreviewContent(nextContent);
      onPreviewContentChange?.(nextContent);
    }
    return saved;
  };
  const saveVisualArtifact = (block: StructuredBlock) => {
    const latestBlock = latestVisualBlockRef.current;
    return onSaveVisualArtifact?.(latestBlock?.id === block.id ? latestBlock : block);
  };

  return (
    <div
      className="flex min-h-0 flex-1 flex-col overflow-hidden"
      data-testid="deepspace-side-panel-preview"
    >
      <div className="border-border-subtle flex flex-wrap items-center gap-2 border-b px-3 py-2 text-xs">
        <FileCode size={14} className="shrink-0 text-teal-700 dark:text-cyan-300" />
        <span className="text-foreground min-w-0 truncate font-mono font-medium">
          {preview.path || preview.title}
        </span>
        {preview.diffStats ? (
          <span className="flex shrink-0 items-center gap-1.5 font-mono text-[11px] font-semibold tabular-nums">
            <span className="text-emerald-700 dark:text-emerald-400">
              +{preview.diffStats.additions}
            </span>
            <span className="text-rose-700 dark:text-rose-400">-{preview.diffStats.deletions}</span>
          </span>
        ) : null}
        <div
          className="border-border-subtle bg-surface-1 ml-auto inline-flex rounded-md border p-0.5 text-[11px]"
          role="tablist"
        >
          {isRichVisual ? (
            <button
              type="button"
              role="tab"
              aria-selected={mode === "preview"}
              onClick={() => setMode("preview")}
              className={`rounded px-2 py-0.5 font-medium transition ${
                mode === "preview"
                  ? "bg-surface-2 text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Preview
            </button>
          ) : null}
          {hasDiff ? (
            <button
              type="button"
              role="tab"
              aria-selected={mode === "diff"}
              onClick={() => setMode("diff")}
              className={`rounded px-2 py-0.5 font-medium transition ${
                mode === "diff"
                  ? "bg-surface-2 text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Diff
            </button>
          ) : null}
          <button
            type="button"
            role="tab"
            aria-selected={mode === "code"}
            onClick={() => setMode("code")}
            className={`rounded px-2 py-0.5 font-medium transition ${
              mode === "code"
                ? "bg-surface-2 text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {isRichVisual ? "Source" : "File"}
          </button>
        </div>
      </div>

      {mode === "preview" && preview.kind === "html" ? (
        <iframe
          title={preview.title}
          sandbox="allow-scripts"
          srcDoc={preview.content}
          className="min-h-0 w-full flex-1 border-0 bg-white"
        />
      ) : mode === "preview" && isRichVisual ? (
        <div className="custom-scrollbar min-h-0 flex-1 overflow-auto p-4">
          <DeepSpaceMarkdownRenderer
            content={`\`\`\`${preview.kind === "diagram" ? "mermaid" : preview.kind}\n${previewContent}\n\`\`\``}
            messageId={preview.messageId}
            onVisualBlockChange={persistVisualBlock}
            onSaveVisualArtifact={saveVisualArtifact}
          />
        </div>
      ) : mode === "diff" && preview.diffStats?.diffLines ? (
        <div
          className="custom-scrollbar min-h-0 flex-1 overflow-auto font-mono text-[11.5px] leading-5"
          data-testid="deepspace-side-panel-diff"
        >
          <InlineDiffCommentTable
            filePath={preview.path || preview.diffStats.path || preview.title}
            diffLines={preview.diffStats.diffLines}
            keyPrefix={`${preview.id}-diff`}
            reviewComments={reviewComments}
            onAddReviewComment={onAddReviewComment}
            renderLine={(text) => renderHighlightedLineTokens(text, lang)}
          />
        </div>
      ) : (
        <div className="custom-scrollbar min-h-0 flex-1 overflow-auto p-3">
          <CodeBlock language={lang} value={preview.content} enableRichPreview={false} autoHeight />
        </div>
      )}
    </div>
  );
}

/** Applications returned by the host's verified launcher catalog. */
export function OpenWithDropdown({
  open,
  position,
  apps,
  loading,
  error,
  onAppSelect,
  onClose,
}: {
  open: boolean;
  position: { top: number; left: number; workspaceRoot: string } | null;
  apps: Array<{ id: string; name: string; category: string }>;
  loading: boolean;
  error: string | null;
  onAppSelect: (appId: string, workspaceRoot: string) => void;
  onClose: () => void;
}) {
  if (!open || !position) return null;

  return (
    <>
      <button
        className="fixed inset-0 z-[90] cursor-default"
        aria-label="Close open-with menu"
        onClick={onClose}
      />
      <div
        style={{
          top: position.top,
          left: Math.min(position.left, Math.max(8, window.innerWidth - 280)),
        }}
        role="menu"
        aria-label="Open workspace with"
        className="border-border-subtle bg-surface-1 fixed z-[100] max-h-[min(70vh,28rem)] w-64 overflow-y-auto rounded-lg border p-1.5 text-xs shadow-xl"
      >
        <p className="text-muted-foreground px-2 py-1.5 text-[10px] font-semibold tracking-wide uppercase">
          Available on this computer
        </p>
        {loading ? <p className="text-muted-foreground px-2 py-2">Loading applications…</p> : null}
        {error ? (
          <p role="alert" className="px-2 py-2 text-rose-400">
            {error}
          </p>
        ) : null}
        {apps.map((app) => {
          const Icon =
            app.category === "terminal"
              ? SquareTerminal
              : app.category === "file-manager"
                ? FolderTree
                : FileCode;
          return (
            <button
              key={app.id}
              type="button"
              role="menuitem"
              onClick={() => onAppSelect(app.id, position.workspaceRoot)}
              className="text-foreground hover:bg-surface-2 flex w-full items-center gap-2 rounded-md px-2 py-2 text-left"
            >
              <Icon size={14} className="text-muted-foreground shrink-0" />
              <span className="min-w-0 flex-1 truncate">{app.name}</span>
              <span className="text-muted-foreground text-[9px]">{app.category}</span>
            </button>
          );
        })}
      </div>
    </>
  );
}

/**
 * The workflow runs of one conversation.
 */
