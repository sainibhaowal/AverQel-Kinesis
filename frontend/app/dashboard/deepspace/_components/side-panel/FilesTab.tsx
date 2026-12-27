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

export interface FilesTabProps {
  /** The conversation whose workspace tree is shown. */
  conversationId: string | null;
  /** The workspace in force for the conversation. */
  workspace?: Workspace | null;
  /** Open loaded, workspace-scoped content in its own review tab. */
  onFileOpen?: (file: WorkspaceFile, workspaceRoot: string) => void;
}

export interface DirectoryListing {
  entries: WorkspaceEntry[];
  error: string | null;
  /** The refresh token this listing was fetched for; an older one is stale. */
  token: number;
}

/**
 * The workspace files of one conversation.
 *
 * Directories expand inline and fetch their entries on the first open. Clicking
 * a file loads its text into a separate review tab.
 */
export function FilesTab({ conversationId, workspace, onFileOpen }: FilesTabProps) {
  const [directories, setDirectories] = useState<Record<string, DirectoryListing>>({});
  const [expandedPaths, setExpandedPaths] = useState<Set<string>>(new Set());
  const [fileError, setFileError] = useState<string | null>(null);
  const [actionStatus, setActionStatus] = useState<string | null>(null);
  const [loadingPath, setLoadingPath] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [activeWorkspace, setActiveWorkspace] = useState<Workspace | null>(workspace ?? null);
  const [copiedEntry, setCopiedEntry] = useState<WorkspaceEntry | null>(null);
  const [mutatingPath, setMutatingPath] = useState<string | null>(null);

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (workspace) {
      setActiveWorkspace(workspace);
      setDirectories({});
      setExpandedPaths(new Set());
      setCopiedEntry(null);
      setFileError(null);
      setRefreshToken((prev) => prev + 1);
    }
    // Reset directory state when the active workspace changes.
  }, [workspace]);
  /* eslint-enable react-hooks/set-state-in-effect */
  /* eslint-enable react-hooks/set-state-in-effect */

  useEffect(() => {
    if (!conversationId) {
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const info = await readConversationWorkspace(conversationId);
        if (!cancelled && info.workspace) {
          setActiveWorkspace(info.workspace);
        }
      } catch {
        // Fall back gracefully
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshToken]);

  const [diskRoot, setDiskRoot] = useState<string>("");

  useEffect(() => {
    if (!conversationId) return;
    const visiblePaths = ["", ...expandedPaths];
    const stalePaths = visiblePaths.filter((path) => directories[path]?.token !== refreshToken);
    if (stalePaths.length === 0) return;
    let cancelled = false;
    void (async () => {
      const loaded = await Promise.all(
        stalePaths.map(async (path) => {
          try {
            const result = await listWorkspaceTree(conversationId, path || undefined);
            if (!path && result.root) {
              setDiskRoot(result.root);
            }
            return { path, entries: result.entries, error: null };
          } catch (cause) {
            return {
              path,
              entries: [] as WorkspaceEntry[],
              error: errorMessage(cause, "The workspace files could not be loaded."),
            };
          }
        }),
      );
      if (cancelled) return;
      setDirectories((current) => {
        const next = { ...current };
        for (const result of loaded) {
          next[result.path] = {
            entries: result.entries,
            error: result.error,
            token: refreshToken,
          };
        }
        return next;
      });
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, expandedPaths, directories, refreshToken]);

  const rootListing = directories[""];
  const rootEntries =
    rootListing && rootListing.token === refreshToken ? rootListing.entries : null;
  const error = rootListing && rootListing.token === refreshToken ? rootListing.error : null;

  const toggleDirectory = (entry: WorkspaceEntry) => {
    setExpandedPaths((current) => {
      const next = new Set(current);
      if (next.has(entry.path)) next.delete(entry.path);
      else next.add(entry.path);
      return next;
    });
  };

  const openFile = async (entry: WorkspaceEntry) => {
    if (!conversationId) return;
    setLoadingPath(entry.path);
    setFileError(null);
    try {
      const loaded = await readWorkspaceFileForPreview(conversationId, entry.path);
      onFileOpen?.(loaded, activeWorkspace?.path || diskRoot);
    } catch (cause) {
      setFileError(errorMessage(cause, "The file could not be read."));
    } finally {
      setLoadingPath(null);
    }
  };

  const copyEntry = (entry: WorkspaceEntry) => {
    setCopiedEntry(entry);
    setFileError(null);
    setActionStatus(`${entry.name} is ready to paste.`);
  };

  const pasteEntry = async (destinationDirectory: string) => {
    if (!conversationId || !copiedEntry || mutatingPath) return;
    setMutatingPath(copiedEntry.path);
    setFileError(null);
    setActionStatus(null);
    try {
      const result = await copyWorkspaceEntry(
        conversationId,
        copiedEntry.path,
        destinationDirectory,
      );
      setRefreshToken((token) => token + 1);
      setActionStatus(`Created ${result.path}`);
    } catch (cause) {
      setFileError(errorMessage(cause, "The workspace entry could not be pasted."));
    } finally {
      setMutatingPath(null);
    }
  };

  const renameEntry = async (entry: WorkspaceEntry) => {
    if (!conversationId || mutatingPath) return;
    const newName = window.prompt("Enter a new name", entry.name)?.trim();
    if (!newName || newName === entry.name) return;
    setMutatingPath(entry.path);
    setFileError(null);
    setActionStatus(null);
    try {
      const newPath = await renameWorkspaceEntry(conversationId, entry.path, newName);
      if (copiedEntry?.path === entry.path) {
        setCopiedEntry({ ...copiedEntry, name: newName, path: newPath });
      } else if (copiedEntry?.path.startsWith(`${entry.path}/`)) {
        setCopiedEntry({
          ...copiedEntry,
          path: `${newPath}${copiedEntry.path.slice(entry.path.length)}`,
        });
      }
      setRefreshToken((token) => token + 1);
      setActionStatus(`Renamed to ${newPath}`);
    } catch (cause) {
      setFileError(errorMessage(cause, "The workspace entry could not be renamed."));
    } finally {
      setMutatingPath(null);
    }
  };

  const deleteEntry = async (entry: WorkspaceEntry) => {
    if (!conversationId || mutatingPath) return;
    const description = entry.kind === "directory" ? "folder and everything inside it" : "file";
    if (!window.confirm(`Delete ${description} “${entry.name}”? This cannot be undone.`)) return;
    setMutatingPath(entry.path);
    setFileError(null);
    setActionStatus(null);
    try {
      await deleteWorkspaceEntry(conversationId, entry.path);
      if (copiedEntry?.path === entry.path || copiedEntry?.path.startsWith(`${entry.path}/`)) {
        setCopiedEntry(null);
      }
      setRefreshToken((token) => token + 1);
      setActionStatus(`Deleted ${entry.name}`);
    } catch (cause) {
      setFileError(errorMessage(cause, "The workspace entry could not be deleted."));
    } finally {
      setMutatingPath(null);
    }
  };

  const entryActions = (entry: WorkspaceEntry) => {
    const parent = entry.path.includes("/") ? entry.path.slice(0, entry.path.lastIndexOf("/")) : "";
    const pasteDestination = entry.kind === "directory" ? entry.path : parent;
    return (
      <div className="flex shrink-0 items-center gap-0.5 pr-1">
        <button
          type="button"
          aria-label={`Copy ${entry.name}`}
          title={`Copy ${entry.name}`}
          disabled={mutatingPath !== null}
          onClick={() => copyEntry(entry)}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 disabled:opacity-40"
        >
          <Copy size={12} />
        </button>
        <button
          type="button"
          aria-label={`Paste into ${entry.kind === "directory" ? entry.name : "parent folder of " + entry.name}`}
          title={`Paste into ${entry.kind === "directory" ? entry.name : "parent folder"}`}
          disabled={!copiedEntry || mutatingPath !== null}
          onClick={() => void pasteEntry(pasteDestination)}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 disabled:opacity-40"
        >
          <ClipboardPaste size={12} />
        </button>
        <button
          type="button"
          aria-label={`Rename ${entry.name}`}
          title={`Rename ${entry.name}`}
          disabled={mutatingPath !== null}
          onClick={() => void renameEntry(entry)}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 disabled:opacity-40"
        >
          <Pencil size={12} />
        </button>
        <button
          type="button"
          aria-label={`Delete ${entry.name}`}
          title={`Delete ${entry.name}`}
          disabled={mutatingPath !== null}
          onClick={() => void deleteEntry(entry)}
          className="text-muted-foreground rounded p-1 hover:bg-rose-500/15 hover:text-rose-400 disabled:opacity-40"
        >
          <Trash2 size={12} />
        </button>
      </div>
    );
  };

  const renderEntries = (listed: WorkspaceEntry[], depth: number) =>
    listed.map((entry) => {
      if (entry.kind === "directory") {
        const isExpanded = expandedPaths.has(entry.path);
        const children = directories[entry.path];
        const childrenReady = Boolean(children) && children?.token === refreshToken;
        return (
          <li key={entry.path}>
            <div className="group hover:bg-surface-1 flex items-center rounded-md">
              <button
                type="button"
                aria-expanded={isExpanded}
                onClick={() => toggleDirectory(entry)}
                style={{ paddingLeft: `${depth * 12 + 6}px` }}
                className="text-foreground/80 flex min-w-0 flex-1 items-center gap-1.5 py-1.5 pr-1 text-left text-[11px] transition"
              >
                <ChevronRight
                  size={12}
                  className={`text-muted-foreground shrink-0 transition-transform ${isExpanded ? "rotate-90" : ""}`}
                />
                <Folder size={13} className="text-primary shrink-0" />
                <span className="truncate">{entry.name}</span>
              </button>
              {entryActions(entry)}
            </div>
            {isExpanded ? (
              childrenReady ? (
                children && children.entries.length > 0 ? (
                  <ul className="space-y-0.5">{renderEntries(children.entries, depth + 1)}</ul>
                ) : children?.error ? (
                  <p role="alert" className="py-1.5 pl-6 text-[10px] leading-4 text-rose-200">
                    {children.error}
                  </p>
                ) : (
                  <p className="text-muted-foreground py-1.5 pl-6 text-[10px]">Empty directory</p>
                )
              ) : (
                <p className="text-muted-foreground flex items-center gap-1.5 py-1.5 pl-6 text-[10px]">
                  <AverQelLoader size={11} className="animate-spin" />
                  Loading folder
                </p>
              )
            ) : null}
          </li>
        );
      }
      return (
        <li key={entry.path}>
          <div className="group hover:bg-surface-1 flex items-center rounded-md">
            <button
              type="button"
              onClick={() => void openFile(entry)}
              disabled={loadingPath !== null}
              style={{ paddingLeft: `${depth * 12 + 20}px` }}
              className="text-foreground/70 hover:text-foreground flex min-w-0 flex-1 items-center gap-1.5 py-1.5 pr-1 text-left text-[11px] transition"
            >
              <FileText size={13} className="text-muted-foreground shrink-0" />
              <span className="truncate">{entry.name}</span>
            </button>
            {entryActions(entry)}
          </div>
        </li>
      );
    });

  const displayPath = activeWorkspace?.path || diskRoot;
  const pathCut = displayPath
    ? Math.max(displayPath.lastIndexOf("/"), displayPath.lastIndexOf("\\")) + 1
    : 0;
  const dirPart = displayPath ? displayPath.slice(0, pathCut) : "";
  const namePart = displayPath ? displayPath.slice(pathCut) : "";

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-border-subtle flex items-center gap-2 border-b px-3 py-2">
        <span
          title={displayPath || undefined}
          className="min-w-0 flex-1 cursor-default truncate font-mono text-[11px] select-text"
        >
          {dirPart ? (
            <span className="text-muted-foreground opacity-60">
              {dirPart.replace(/^\/home\/[^/]+/, "~")}
            </span>
          ) : null}
          <span className="text-foreground font-semibold">{namePart || "Workspace"}</span>
        </span>
        {copiedEntry ? (
          <span
            className="text-muted-foreground max-w-24 truncate text-[9px]"
            title={`Copied: ${copiedEntry.path}`}
          >
            Copied: {copiedEntry.name}
          </span>
        ) : null}
        <button
          type="button"
          aria-label="Paste into workspace root"
          title="Paste into workspace root"
          disabled={!copiedEntry || mutatingPath !== null}
          onClick={() => void pasteEntry("")}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground flex shrink-0 items-center gap-1 rounded-md p-1 text-[10px] disabled:opacity-40"
        >
          <ClipboardPaste size={12} />
          <span>Paste</span>
        </button>
        <button
          type="button"
          aria-label="Refresh the workspace files"
          onClick={() => setRefreshToken((token) => token + 1)}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground shrink-0 rounded-md p-1 transition"
        >
          {rootEntries === null ? <AverQelLoader size={12} /> : <RefreshCw size={12} />}
        </button>
      </div>

      {error ? (
        <p
          role="alert"
          className="mx-3 mb-2 rounded-lg border border-rose-500/25 bg-rose-500/10 px-2 py-1.5 text-[10px] leading-4 text-rose-700 dark:text-rose-300"
        >
          {error}
        </p>
      ) : null}

      <div className="custom-scrollbar min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {!conversationId ? (
          <p className="text-muted-foreground px-2 py-4 text-[11px]">
            Open a conversation to browse its workspace files.
          </p>
        ) : rootEntries === null ? (
          <div className="flex justify-center p-4">
            <AverQelLoader size={16} className="text-primary animate-spin" />
          </div>
        ) : rootEntries.length === 0 ? (
          <p className="text-muted-foreground px-2 py-4 text-[11px]">
            This conversation has no workspace files yet.
          </p>
        ) : (
          <ul className="space-y-0.5">{renderEntries(rootEntries, 0)}</ul>
        )}
      </div>

      {loadingPath ? (
        <p
          role="status"
          className="border-border-subtle text-muted-foreground border-t px-3 py-2 text-xs"
        >
          Opening {loadingPath}…
        </p>
      ) : null}
      {fileError ? (
        <p role="alert" className="border-t border-rose-500/20 px-3 py-2 text-xs text-rose-400">
          {fileError}
        </p>
      ) : null}
      {actionStatus ? (
        <p
          role="status"
          className="border-border-subtle text-muted-foreground border-t px-3 py-1.5 text-[10px]"
        >
          {actionStatus}
        </p>
      ) : null}
      {!loadingPath && !fileError ? (
        <div className="border-border-subtle/60 flex flex-1 flex-col items-center justify-center border-t px-5 text-center">
          <FileCode size={22} className="text-muted-foreground/60 mb-2" />
          <p className="text-foreground/80 text-xs font-medium">Workspace files</p>
          <p className="text-muted-foreground mt-1 max-w-xs text-[11px] leading-5">
            Select a file to open it in a review tab. Your open files stay available as tabs above.
          </p>
        </div>
      ) : null}
    </div>
  );
}
