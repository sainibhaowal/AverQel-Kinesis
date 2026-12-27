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

export function FileReviewTab({
  conversationId,
  file,
  workspaceRoot,
  diffStats,
  initialMode = "file",
  openWithError,
  onOpenWith,
  onRefresh,
  reviewComments,
  onAddReviewComment,
}: {
  conversationId: string | null;
  file: WorkspaceFile;
  workspaceRoot: string;
  diffStats?: NonNullable<AgentStep["diffStats"]>;
  initialMode?: "diff" | "file";
  openWithError: string | null;
  onOpenWith: (button: HTMLButtonElement, workspaceRoot: string) => void;
  onRefresh: () => Promise<void>;
  reviewComments?: LineReviewComment[];
  onAddReviewComment?: (comment: Omit<LineReviewComment, "id">) => void;
}) {
  const [lineWrap, setLineWrap] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [archiveEntry, setArchiveEntry] = useState<WorkspaceFile | null>(null);
  const [archiveLoading, setArchiveLoading] = useState(false);
  const lineCount = Math.max(1, file.content.split("\n").length);

  const displayedFile = archiveEntry ?? file;
  const displayedExt = displayedFile.path.split(".").pop()?.toLowerCase() ?? "";
  const displayedMime = displayedFile.mime_type ?? "text/plain";
  const displayedKind = libraryFileKind(displayedFile.path, displayedMime);
  const isHtml = displayedExt === "html" || displayedExt === "htm" || displayedMime === "text/html";
  const isRichBinaryFormat = [
    "image",
    "svg",
    "video",
    "audio",
    "pdf",
    "docx",
    "pptx",
    "spreadsheet",
    "archive",
  ].includes(displayedKind);
  const isOpaqueBinary = Boolean(displayedFile.is_binary) && !isRichBinaryFormat;
  const hasFormatPreview = isHtml || isOpaqueBinary || libraryKindSupportsPreview(displayedKind);
  const hasSourceTextTab =
    !displayedFile.is_binary &&
    !["image", "video", "audio", "pdf", "archive"].includes(displayedKind);

  const fileKind = libraryFileKind(file.path, file.mime_type ?? "");
  const initialExt = file.path.split(".").pop()?.toLowerCase() ?? "";
  const initialIsHtml =
    initialExt === "html" || initialExt === "htm" || file.mime_type === "text/html";
  const initialSupportsPreview =
    initialIsHtml || Boolean(file.is_binary) || libraryKindSupportsPreview(fileKind);
  const [viewMode, setViewMode] = useState<"diff" | "file" | "preview">(
    initialMode === "diff" && diffStats ? "diff" : initialSupportsPreview ? "preview" : "file",
  );
  const activeMode: "diff" | "file" | "preview" =
    viewMode === "diff" && !diffStats
      ? hasFormatPreview
        ? "preview"
        : "file"
      : viewMode === "preview" && !hasFormatPreview
        ? "file"
        : viewMode === "file" && !hasSourceTextTab
          ? "preview"
          : viewMode;
  const archiveEntries = archiveEntry
    ? null
    : (file.archive_entries?.map((entry) => ({
        name: entry.name,
        directory: entry.directory,
        compressedSize: entry.compressed_size,
        size: entry.size,
      })) ?? null);

  const openArchiveEntry = async (entry: { name: string; directory: boolean }) => {
    if (!conversationId || entry.directory) return;
    setArchiveLoading(true);
    setRefreshError(null);
    try {
      const response = (await fetchWithAuth(
        `/deepspace/chats/${encodeURIComponent(conversationId)}/workspace/file/archive?path=${encodeURIComponent(file.path)}&entry=${encodeURIComponent(entry.name)}`,
        { timeoutMs: 30_000 },
      )) as Response;
      if (!response.ok) throw new Error(`Archive entry could not be opened (${response.status}).`);
      const contentType =
        response.headers.get("content-type")?.split(";", 1)[0]?.trim() || "text/plain";
      const raw = await response.blob();
      const textLike =
        contentType.startsWith("text/") ||
        contentType === "application/json" ||
        contentType === "application/xml" ||
        contentType === "application/yaml";
      const previewUrl = textLike ? null : URL.createObjectURL(raw);
      const content = textLike ? await raw.text() : "";
      setArchiveEntry({
        path: `${file.path}#${entry.name}`,
        content,
        truncated: false,
        language: null,
        size_bytes: raw.size,
        mime_type: contentType,
        is_binary: !textLike,
        preview_url: previewUrl,
      });
    } catch (cause) {
      setRefreshError(errorMessage(cause, "The archive entry could not be opened."));
    } finally {
      setArchiveLoading(false);
    }
  };

  const goBackToArchive = () => {
    if (archiveEntry?.preview_url) URL.revokeObjectURL(archiveEntry.preview_url);
    setArchiveEntry(null);
  };

  const refresh = async () => {
    setRefreshing(true);
    setRefreshError(null);
    try {
      await onRefresh();
    } catch (cause) {
      setRefreshError(errorMessage(cause, "The file could not be refreshed."));
    } finally {
      setRefreshing(false);
    }
  };

  const handleDownload = async () => {
    if (!conversationId) return;
    setDownloading(true);
    setRefreshError(null);
    try {
      await downloadWorkspaceFile(conversationId, file.path);
    } catch (cause) {
      setRefreshError(errorMessage(cause, "The file could not be downloaded."));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="bg-surface-0/40 flex h-full min-h-0 w-full flex-col">
      <div className="border-border-subtle flex min-w-0 items-center gap-2 border-b px-3 py-2">
        {archiveEntry ? (
          <button
            type="button"
            aria-label="Back to archive"
            title="Back to archive"
            onClick={goBackToArchive}
            className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5"
          >
            <ChevronLeft size={14} />
          </button>
        ) : null}
        <div
          className="min-w-0 flex-1 truncate font-mono text-[11px]"
          title={`${workspaceRoot}/${file.path}`}
        >
          <span className="text-muted-foreground">
            {workspaceRoot.replace(/^\/home\/[^/]+/, "~")}/
          </span>
          <span className="text-foreground">{file.path}</span>
        </div>
        {conversationId ? (
          <button
            type="button"
            aria-label="Download file"
            title="Download file"
            disabled={downloading}
            onClick={() => void handleDownload()}
            className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5 disabled:opacity-40"
          >
            <Download size={14} />
          </button>
        ) : null}
        <button
          type="button"
          aria-label="Open workspace with an application"
          title="Open workspace with…"
          disabled={!workspaceRoot}
          onClick={(event) => onOpenWith(event.currentTarget, workspaceRoot)}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ExternalLink size={14} />
        </button>
        <button
          type="button"
          aria-label="Refresh file content"
          title="Refresh file content"
          disabled={refreshing}
          onClick={() => void refresh()}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5 disabled:opacity-40"
        >
          <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
        </button>
      </div>
      <div className="border-border-subtle/70 flex items-center gap-1.5 border-b px-2 py-1">
        {diffStats || hasFormatPreview ? (
          <div
            role="tablist"
            aria-label="File review mode"
            className="border-border-subtle bg-surface-1/70 inline-flex items-center rounded-md border p-0.5 text-[10px]"
          >
            {diffStats ? (
              <button
                type="button"
                role="tab"
                aria-selected={activeMode === "diff"}
                onClick={() => setViewMode("diff")}
                className={`rounded px-2 py-0.5 font-medium transition ${
                  activeMode === "diff"
                    ? "bg-surface-2 text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Diff{" "}
                <span className="ml-1 font-mono text-emerald-700 dark:text-emerald-400">
                  +{diffStats.additions}
                </span>{" "}
                <span className="font-mono text-rose-700 dark:text-rose-400">
                  -{diffStats.deletions}
                </span>
              </button>
            ) : null}
            {hasSourceTextTab ? (
              <button
                type="button"
                role="tab"
                aria-selected={activeMode === "file"}
                onClick={() => setViewMode("file")}
                className={`rounded px-2 py-0.5 font-medium transition ${
                  activeMode === "file"
                    ? "bg-surface-2 text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                File
              </button>
            ) : null}
            {hasFormatPreview ? (
              <button
                type="button"
                role="tab"
                aria-selected={activeMode === "preview"}
                onClick={() => setViewMode("preview")}
                className={`rounded px-2 py-0.5 font-medium transition ${
                  activeMode === "preview"
                    ? "bg-surface-2 text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Preview
              </button>
            ) : null}
          </div>
        ) : null}
        <button
          type="button"
          aria-label="Toggle line wrap"
          title={lineWrap ? "Disable line wrap" : "Enable line wrap"}
          aria-pressed={lineWrap}
          onClick={() => setLineWrap((current) => !current)}
          className={`rounded-md p-1.5 transition ${lineWrap ? "bg-surface-1 text-foreground" : "text-muted-foreground hover:bg-surface-1 hover:text-foreground"}`}
        >
          <AlignLeft size={14} />
        </button>
        <span className="text-muted-foreground ml-auto text-[10px]">
          {displayedFile.mime_type ?? file.language ?? "Plain text"}
          {typeof displayedFile.size_bytes === "number"
            ? ` · ${formatWorkspaceBytes(displayedFile.size_bytes)}`
            : ""}
          {displayedFile.truncated ? " · Preview truncated" : ""}
        </span>
      </div>
      {refreshError || openWithError ? (
        <p
          role="alert"
          className="border-b border-rose-500/20 bg-rose-500/5 px-3 py-2 text-xs text-rose-400"
        >
          {refreshError ?? openWithError}
        </p>
      ) : null}
      {activeMode === "preview" ? (
        <div
          className={`library-preview-canvas custom-scrollbar flex min-h-0 flex-1 flex-col overflow-auto ${isHtml ? "p-0" : "p-3"}`}
          data-testid="deepspace-side-panel-file-preview"
        >
          {archiveLoading ? (
            <div className="text-muted-foreground flex h-full items-center justify-center text-xs">
              Loading archive entry…
            </div>
          ) : isHtml ? (
            <iframe
              title={displayedFile.path}
              sandbox="allow-scripts"
              srcDoc={displayedFile.content}
              className="min-h-0 w-full flex-1 border-0 bg-white"
            />
          ) : displayedFile.preview_error ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-xs">
              <p className="text-rose-500 dark:text-rose-300">{displayedFile.preview_error}</p>
              {conversationId ? (
                <button
                  type="button"
                  onClick={() => void handleDownload()}
                  className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold"
                >
                  <Download size={13} /> Download file
                </button>
              ) : null}
            </div>
          ) : isOpaqueBinary ? (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
              <div className="border-border-subtle bg-surface-1 rounded-2xl border px-5 py-4 text-xs">
                <p className="text-foreground font-semibold">
                  {displayedFile.path.split(/[\\/]/).at(-1)}
                </p>
                <p className="text-muted-foreground mt-1">
                  {displayedMime}
                  {typeof displayedFile.size_bytes === "number"
                    ? ` · ${formatWorkspaceBytes(displayedFile.size_bytes)}`
                    : ""}
                </p>
                <p className="text-muted-foreground mt-2 max-w-xs text-[11px]">
                  This binary format cannot be rendered inline. Download it or open the workspace in
                  an application.
                </p>
                <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                  {conversationId ? (
                    <button
                      type="button"
                      onClick={() => void handleDownload()}
                      className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold"
                    >
                      <Download size={13} /> Download
                    </button>
                  ) : null}
                  {workspaceRoot ? (
                    <button
                      type="button"
                      onClick={(event) => onOpenWith(event.currentTarget, workspaceRoot)}
                      className="border-border-subtle bg-surface-2 text-foreground inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
                    >
                      <ExternalLink size={13} /> Open with…
                    </button>
                  ) : null}
                </div>
              </div>
            </div>
          ) : (
            <LibraryPreview
              kind={displayedKind}
              contentType={displayedMime}
              value={displayedFile.content}
              previewUrl={displayedFile.preview_url}
              archiveEntries={archiveEntries}
              onArchiveEntrySelect={openArchiveEntry}
              contentTruncated={displayedFile.truncated}
              sizeBytes={displayedFile.size_bytes}
            />
          )}
        </div>
      ) : activeMode === "diff" && diffStats ? (
        <div
          className="custom-scrollbar min-h-0 flex-1 overflow-auto font-mono text-[11.5px] leading-5"
          data-testid="deepspace-side-panel-diff"
        >
          {diffStats.diffLines && diffStats.diffLines.length > 0 ? (
            <InlineDiffCommentTable
              filePath={diffStats.path}
              diffLines={diffStats.diffLines}
              keyPrefix={`${diffStats.path}-panel`}
              lineWrap={lineWrap}
              reviewComments={reviewComments}
              onAddReviewComment={onAddReviewComment}
              renderLine={(text) =>
                renderHighlightedLineTokens(
                  text,
                  file.language ?? (file.path.split(".").pop()?.toLowerCase() || "typescript"),
                )
              }
            />
          ) : (
            <p className="text-muted-foreground p-4 text-xs">No line-level diff recorded.</p>
          )}
        </div>
      ) : (
        <div className="custom-scrollbar flex min-h-0 flex-1 overflow-auto font-mono text-[12px] leading-5">
          <pre
            aria-hidden="true"
            className="border-border-subtle/50 bg-surface-1/60 text-muted-foreground/60 sticky left-0 border-r px-3 py-3 text-right select-none"
          >
            {Array.from({ length: lineCount }, (_, index) => String(index + 1)).join("\n")}
          </pre>
          <pre
            className={`text-foreground min-w-0 flex-1 px-4 py-3 ${lineWrap ? "break-words whitespace-pre-wrap" : "w-max min-w-full whitespace-pre"}`}
          >
            {file.content.split("\n").map((lineText, idx) => (
              <div key={`file-line-${idx}`}>
                {lineText
                  ? renderHighlightedLineTokens(
                      lineText,
                      file.language ?? (file.path.split(".").pop()?.toLowerCase() || "typescript"),
                    )
                  : " "}
              </div>
            ))}
          </pre>
        </div>
      )}
    </div>
  );
}

/** Render an unsaved virtual code file, reviewable diff, HTML preview, or diagram/chart tab. */
