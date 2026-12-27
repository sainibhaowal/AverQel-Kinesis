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

import DeepSpaceJobsPanel from "./DeepSpaceJobsPanel";
import DeepSpaceMCPEventsPanel from "./DeepSpaceMCPEventsPanel";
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
  isRecord,
  errorMessage,
  type DeepSpaceSidePanelTab,
  type OpenTab,
  type FileDiffMap,
  type DeepSpaceSidePanelProps,
} from "../side-panel/side-panel-shared";
import { TabBar } from "../side-panel/SidePanelTabBar";
import { FileReviewTab } from "../side-panel/FileReviewTab";
import { PreviewPanelTab, OpenWithDropdown } from "../side-panel/PreviewPanelTab";
import { WorkflowsTab } from "../side-panel/WorkflowsTab";
import { TrajectoryTab, DeliverablesTab } from "../side-panel/DeliverablesTab";
import { FilesTab } from "../side-panel/FilesTab";
import { TerminalTab } from "../side-panel/TerminalTab";
import { BrowserTab } from "../side-panel/BrowserTab";

export type { DeepSpaceSidePanelTab, OpenTab, FileDiffMap, DeepSpaceSidePanelProps };
export { WorkflowsTab, TrajectoryTab, DeliverablesTab };

/**
 * The right-hand side panel of the DeepSpace chat.
 *
 * It shows the conversation workspace files, its terminal sessions, and an
 * in-app browser beside the chat. The panel is a fixed-width sibling column,
 * so the chat keeps its own width while the panel is open.
 */
export default function DeepSpaceSidePanel({
  conversationId,
  workspace,
  open,
  initialTab = "start",
  tab,
  onTabChange,
  terminalShell,
  startTerminal,
  fileDiffs,
  requestedFileDiff,
  requestedPreview,
  onVisualBlockChange,
  onSaveVisualArtifact,
  reviewComments,
  onAddReviewComment,
}: DeepSpaceSidePanelProps) {
  const [mounted, setMounted] = useState(open);
  const [entered, setEntered] = useState(false);
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (open) {
      setMounted(true);
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        setEntered(true);
        return;
      }
      let raf2 = 0;
      const raf1 = window.requestAnimationFrame(() => {
        raf2 = window.requestAnimationFrame(() => setEntered(true));
      });
      return () => {
        window.cancelAnimationFrame(raf1);
        window.cancelAnimationFrame(raf2);
      };
    }
    setEntered(false);
    const exitDuration = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 1 : 300;
    const timer = window.setTimeout(() => setMounted(false), exitDuration);
    return () => window.clearTimeout(timer);
  }, [open]);
  /* eslint-enable react-hooks/set-state-in-effect */
  if (!mounted) return null;

  return (
    <SidePanel
      conversationId={conversationId}
      workspace={workspace}
      initialTab={initialTab}
      tab={tab}
      onTabChange={onTabChange}
      terminalShell={terminalShell}
      startTerminal={startTerminal}
      fileDiffs={fileDiffs}
      requestedFileDiff={requestedFileDiff}
      requestedPreview={requestedPreview}
      onVisualBlockChange={onVisualBlockChange}
      onSaveVisualArtifact={onSaveVisualArtifact}
      reviewComments={reviewComments}
      onAddReviewComment={onAddReviewComment}
      closing={!open || !entered}
    />
  );
}

interface SidePanelProps {
  /** The conversation whose workspace, terminals, and browser preview are shown. */
  conversationId: string | null;
  /** The workspace in force for the conversation. */
  workspace?: Workspace | null;
  /** The tab shown when the panel opens. */
  initialTab: DeepSpaceSidePanelTab;
  /** The tab the panel shows. A change moves the panel to that tab. */
  tab?: DeepSpaceSidePanelTab;
  /** Called when the user picks another tab. */
  onTabChange?: (tab: DeepSpaceSidePanelTab) => void;
  /** The shell a new terminal session runs under when the tab opens. */
  terminalShell?: TerminalShell;
  /** Whether the terminal tab opens a session of its own when it appears. */
  startTerminal?: boolean;
  fileDiffs?: FileDiffMap;
  requestedFileDiff?: { path: string; seq: number; preferDiff?: boolean } | null;
  requestedPreview?: DeepSpacePreviewRequest | null;
  onVisualBlockChange?: (
    messageId: string,
    block: StructuredBlock,
  ) => void | boolean | Promise<void | boolean>;
  onSaveVisualArtifact?: (block: StructuredBlock) => void | Promise<void>;
  reviewComments?: LineReviewComment[];
  onAddReviewComment?: (comment: Omit<LineReviewComment, "id">) => void;
  closing?: boolean;
}

/** The open panel. It is mounted fresh every time the panel opens. */
function SidePanel({
  conversationId,
  workspace,
  initialTab = "start",
  tab,
  onTabChange,
  terminalShell,
  startTerminal,
  fileDiffs,
  requestedFileDiff,
  requestedPreview = null,
  onVisualBlockChange,
  onSaveVisualArtifact,
  reviewComments,
  onAddReviewComment,
  closing = false,
}: SidePanelProps) {
  const controlledType = tab;
  const [initialOpenTab] = useState<OpenTab>(() => {
    const type = controlledType ?? initialTab;
    return {
      id: nextTabId(),
      type,
      label: TAB_LABELS[type],
      startTerminal: type === "terminal" && Boolean(startTerminal),
    };
  });
  const [openTabs, setOpenTabs] = useState<OpenTab[]>([initialOpenTab]);
  const [userActiveTabId, setUserActiveTabId] = useState(initialOpenTab.id);
  const [activeTabByPane, setActiveTabByPane] = useState<Map<number, string>>(
    () => new Map([[0, initialOpenTab.id]]),
  );
  const [activePaneIndex, setActivePaneIndex] = useState(0);
  const [activeTerminalShell, setActiveTerminalShell] = useState<TerminalShell>(
    terminalShell ?? "bash",
  );

  // Split panes keep an active tab per pane, so both sides remain useful.
  const [paneAssignments, setPaneAssignments] = useState<Map<string, number>>(new Map());
  const [paneCount, setPaneCount] = useState(1);
  const [splitDirection, setSplitDirection] = useState<"horizontal" | "vertical">("horizontal");

  // Fullscreen mode
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Editable tab title
  const [editingTabId, setEditingTabId] = useState<string | null>(null);
  const [tabTitleDraft, setTabTitleDraft] = useState("");

  // The verified host application catalog backs the file tab's "Open with" menu.
  const [openWithMenuOpen, setOpenWithMenuOpen] = useState(false);
  const [openWithMenuPosition, setOpenWithMenuPosition] = useState<{
    top: number;
    left: number;
    workspaceRoot: string;
  } | null>(null);
  const [openWithApps, setOpenWithApps] = useState<
    Array<{ id: string; name: string; category: string }>
  >([]);
  const [openWithLoading, setOpenWithLoading] = useState(false);
  const [openWithError, setOpenWithError] = useState<string | null>(null);
  const [tabPickerOpen, setTabPickerOpen] = useState(false);

  // Publish the conversation to every registered slot, so a module-provided
  // panel or toolbar action can read it through `useSlotContext`.
  const registry = useModuleRegistry();
  useEffect(() => {
    registry.setContext({ conversationId: conversationId ?? null });
  }, [registry, conversationId]);

  const previousControlledType = useRef(controlledType);
  // Parent-driven navigation opens or selects a surface only when the value
  // changes. File review tabs remain locally selectable while the parent
  // continues to report the last tool surface.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (previousControlledType.current === controlledType) return;
    previousControlledType.current = controlledType;
    if (!controlledType) return;
    const existing = openTabs.find(
      (t) => t.type === controlledType && (t.type !== "terminal" || t.id === userActiveTabId),
    );
    if (existing) {
      const paneIndex = paneAssignments.get(existing.id) ?? 0;
      setUserActiveTabId(existing.id);
      setActivePaneIndex(paneIndex);
      setActiveTabByPane((current) => new Map(current).set(paneIndex, existing.id));
      return;
    }
    const newId = nextTabId();
    const newTab: OpenTab = {
      id: newId,
      type: controlledType,
      label: TAB_LABELS[controlledType],
      startTerminal: controlledType === "terminal" && Boolean(startTerminal),
    };
    setOpenTabs((current) => [...current, newTab]);
    setPaneAssignments((current) => new Map(current).set(newId, 0));
    setUserActiveTabId(newId);
    setActivePaneIndex(0);
    setActiveTabByPane((current) => new Map(current).set(0, newId));
  }, [controlledType, openTabs, paneAssignments, startTerminal, userActiveTabId]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const switchTab = (tabId: string) => {
    setUserActiveTabId(tabId);
    const selected = openTabs.find((x) => x.id === tabId);
    if (!selected) return;
    const paneIndex = paneAssignments.get(tabId) ?? 0;
    setActivePaneIndex(paneIndex);
    setActiveTabByPane((current) => new Map(current).set(paneIndex, tabId));
    if (selected.type !== "file" && selected.type !== "preview") onTabChange?.(selected.type);
  };

  const addTab = (type: DeepSpaceSidePanelTab, label?: string, startNewTerminal = false) => {
    const existing = type === "terminal" ? undefined : openTabs.find((t) => t.type === type);
    if (existing) {
      setUserActiveTabId(existing.id);
      const paneIndex = paneAssignments.get(existing.id) ?? activePaneIndex;
      setActivePaneIndex(paneIndex);
      setActiveTabByPane((current) => new Map(current).set(paneIndex, existing.id));
      setTabPickerOpen(false);
      onTabChange?.(type);
      return;
    }
    const newId = nextTabId();
    const newTab: OpenTab = {
      id: newId,
      type,
      label: label ?? (type === "terminal" ? activeTerminalShell : TAB_LABELS[type]),
      startTerminal: type === "terminal" && startNewTerminal,
    };
    const paneIndex = activePaneIndex;
    setOpenTabs((current) => [...current, newTab]);
    setPaneAssignments((current) => new Map(current).set(newId, paneIndex));
    setActiveTabByPane((current) => new Map(current).set(paneIndex, newId));
    setUserActiveTabId(newId);
    setTabPickerOpen(false);
    if (type !== "terminal") onTabChange?.(type);
  };

  const lookupDiffForPath = (filePath: string) => {
    if (!fileDiffs || !filePath) return undefined;
    if (fileDiffs[filePath]) return fileDiffs[filePath];
    const trimmed = filePath.replace(/^\.\//, "");
    if (fileDiffs[trimmed]) return fileDiffs[trimmed];
    return Object.values(fileDiffs).find(
      (entry) =>
        entry.path === filePath ||
        entry.path.replace(/^\.\//, "") === trimmed ||
        entry.path.endsWith(`/${trimmed}`) ||
        trimmed.endsWith(`/${entry.path.replace(/^\.\//, "")}`),
    );
  };

  const openFileTab = (
    file: WorkspaceFile,
    workspaceRoot: string,
    opts?: { preferDiff?: boolean },
  ) => {
    const preferDiff = opts?.preferDiff ?? Boolean(lookupDiffForPath(file.path));
    const existing = openTabs.find((t) => t.type === "file" && t.file?.path === file.path);
    if (existing) {
      setOpenTabs((current) =>
        current.map((t) => (t.id === existing.id ? { ...t, file, workspaceRoot, preferDiff } : t)),
      );
      switchTab(existing.id);
      return;
    }
    const id = nextTabId();
    const basename = file.path.split(/[\\/]/).filter(Boolean).at(-1) ?? file.path;
    const reviewTab: OpenTab = {
      id,
      type: "file",
      label: `Review · ${basename}`,
      file,
      workspaceRoot,
      preferDiff,
    };
    const paneIndex = paneAssignments.get(userActiveTabId) ?? activePaneIndex;
    setOpenTabs((current) => [...current, reviewTab]);
    setPaneAssignments((current) => new Map(current).set(id, paneIndex));
    setActivePaneIndex(paneIndex);
    setActiveTabByPane((current) => new Map(current).set(paneIndex, id));
    setUserActiveTabId(id);
  };

  const openPathInReview = async (targetPath: string, preferDiff = true) => {
    if (!conversationId || !targetPath) return;
    const root = workspace?.path ?? "";
    const diffMatch = lookupDiffForPath(targetPath);
    try {
      const loaded = await readWorkspaceFileForPreview(conversationId, targetPath);
      openFileTab(loaded, root, { preferDiff });
    } catch {
      if (diffMatch) {
        const reconstructed = (diffMatch.diffLines ?? [])
          .filter((line) => line.type !== "removed")
          .map((line) => line.text)
          .join("\n");
        openFileTab(
          {
            path: targetPath,
            content: reconstructed,
            truncated: false,
          } as WorkspaceFile,
          root,
          { preferDiff: true },
        );
      }
    }
  };

  const lastOpenedSeqRef = useRef<number | null>(null);
  useEffect(() => {
    if (!requestedFileDiff || requestedFileDiff.seq === lastOpenedSeqRef.current) return;
    lastOpenedSeqRef.current = requestedFileDiff.seq;
    void openPathInReview(requestedFileDiff.path, requestedFileDiff.preferDiff ?? true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedFileDiff?.seq, requestedFileDiff?.path]);

  const openPreviewTab = (preview: DeepSpacePreviewRequest) => {
    const existing = openTabs.find(
      (t) =>
        (t.type === "preview" && t.preview?.id === preview.id) ||
        (preview.path && t.type === "preview" && t.preview?.path === preview.path),
    );
    if (existing) {
      setOpenTabs((current) =>
        current.map((t) => (t.id === existing.id ? { ...t, label: preview.title, preview } : t)),
      );
      switchTab(existing.id);
      return;
    }
    const id = nextTabId();
    const previewTab: OpenTab = {
      id,
      type: "preview",
      label: preview.title,
      preview,
    };
    const paneIndex = paneAssignments.get(userActiveTabId) ?? activePaneIndex;
    setOpenTabs((current) => [...current, previewTab]);
    setPaneAssignments((current) => new Map(current).set(id, paneIndex));
    setActivePaneIndex(paneIndex);
    setActiveTabByPane((current) => new Map(current).set(paneIndex, id));
    setUserActiveTabId(id);
  };

  const lastOpenedPreviewSeqRef = useRef<number | null>(null);
  useEffect(() => {
    if (!requestedPreview || requestedPreview.seq === lastOpenedPreviewSeqRef.current) return;
    lastOpenedPreviewSeqRef.current = requestedPreview.seq;
    openPreviewTab(requestedPreview);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedPreview?.seq, requestedPreview?.id]);

  const closeTab = (tabId: string) => {
    const closing = openTabs.find((t) => t.id === tabId);
    if (closing?.type === "browser") {
      void window.electron?.browserView?.close(closing.id);
    }
    if (!closing) return;
    const paneIndex = paneAssignments.get(tabId) ?? 0;
    const remainingTabs = openTabs.filter((t) => t.id !== tabId);
    const remainingInPane = remainingTabs.filter(
      (t) => (paneAssignments.get(t.id) ?? 0) === paneIndex,
    );
    // A split is only useful while both panes have a tab. Collapse it as soon
    // as either pane becomes empty, and move remaining tabs into pane zero.
    // Keeping a new Start tab assigned to a removed pane leaves its tab
    // highlighted while the old pane keeps rendering stale content.
    const collapseSplit = paneCount > 1 && remainingInPane.length === 0;
    const startTab =
      remainingTabs.length === 0
        ? { id: nextTabId(), type: "start" as const, label: TAB_LABELS.start }
        : null;
    const nextTabs = [...remainingTabs, ...(startTab ? [startTab] : [])];
    const nextPaneAssignments = new Map<string, number>();
    for (const remainingTab of remainingTabs) {
      nextPaneAssignments.set(
        remainingTab.id,
        collapseSplit ? 0 : (paneAssignments.get(remainingTab.id) ?? 0),
      );
    }
    if (startTab) nextPaneAssignments.set(startTab.id, 0);

    const wasGlobalActive = userActiveTabId === tabId;
    const samePaneFallback = remainingInPane.at(-1);
    const nextActiveTab = wasGlobalActive
      ? (samePaneFallback ?? remainingTabs.at(-1) ?? startTab)
      : (openTabs.find((t) => t.id === userActiveTabId) ?? remainingTabs.at(-1) ?? startTab);
    const nextActiveTabId = nextActiveTab?.id;
    const nextActivePane = nextActiveTabId ? (nextPaneAssignments.get(nextActiveTabId) ?? 0) : 0;

    setOpenTabs(nextTabs);
    setPaneAssignments(nextPaneAssignments);
    if (collapseSplit) {
      setPaneCount(1);
      setActivePaneIndex(0);
      setActiveTabByPane(nextActiveTabId ? new Map([[0, nextActiveTabId]]) : new Map());
    } else {
      setActiveTabByPane((current) => {
        const next = new Map(current);
        if (next.get(paneIndex) === tabId) {
          const paneFallback = samePaneFallback ?? startTab;
          if (paneFallback) next.set(paneIndex, paneFallback.id);
          else next.delete(paneIndex);
        }
        if (wasGlobalActive && nextActiveTabId) {
          next.set(nextActivePane, nextActiveTabId);
        }
        return next;
      });
      if (wasGlobalActive && nextActiveTabId) setActivePaneIndex(nextActivePane);
    }
    if (wasGlobalActive && nextActiveTabId) {
      setUserActiveTabId(nextActiveTabId);
      if (nextActiveTab && nextActiveTab.type !== "file" && nextActiveTab.type !== "preview") {
        onTabChange?.(nextActiveTab.type);
      }
    }
    if (closing?.type === "file") setOpenWithError(null);
  };

  // Duplicate the active surface into a second pane; clicking again collapses it.
  const splitActiveTab = () => {
    const active = openTabs.find((t) => t.id === userActiveTabId);
    if (!active) return;
    if (paneCount > 1) {
      setPaneCount(1);
      setPaneAssignments((current) => new Map([...current].map(([id]) => [id, 0])));
      setActiveTabByPane(new Map([[0, userActiveTabId]]));
      setActivePaneIndex(0);
      return;
    }
    const duplicateId = nextTabId();
    const duplicate: OpenTab = {
      ...active,
      id: duplicateId,
      label: `${active.label} · 2`,
      startTerminal: false,
    };
    setOpenTabs((current) => [...current, duplicate]);
    setPaneAssignments((current) => new Map(current).set(duplicateId, 1));
    setActiveTabByPane((current) => new Map(current).set(1, duplicateId));
    setPaneCount(2);
    setActivePaneIndex(1);
    setUserActiveTabId(duplicateId);
  };

  const openWithWorkspace = async (button: HTMLButtonElement, workspaceRoot: string) => {
    const bounds = button.getBoundingClientRect();
    setOpenWithMenuPosition({
      top: bounds.bottom + 4,
      left: bounds.left,
      workspaceRoot,
    });
    setOpenWithMenuOpen(true);
    setOpenWithError(null);
    setOpenWithLoading(true);
    try {
      const response = await fetchWithAuth("/host/open-in-app/apps");
      if (!response.ok) {
        throw new Error(`Available applications could not be loaded (${response.status}).`);
      }
      const payload: unknown = await response.json();
      const apps = Array.isArray(payload)
        ? payload.flatMap((value) => {
            if (
              !isRecord(value) ||
              typeof value.id !== "string" ||
              typeof value.name !== "string"
            ) {
              return [];
            }
            return [
              {
                id: value.id,
                name: value.name,
                category: typeof value.category === "string" ? value.category : "app",
              },
            ];
          })
        : [];
      setOpenWithApps(apps);
      if (!apps.length) {
        setOpenWithError("No compatible desktop applications are available on this host.");
      }
    } catch (cause) {
      setOpenWithApps([]);
      setOpenWithError(errorMessage(cause, "Available applications could not be loaded."));
    } finally {
      setOpenWithLoading(false);
    }
  };

  const launchWithApp = async (appId: string, workspaceRoot: string) => {
    try {
      const response = await fetchWithAuth("/host/open-in-app/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ app_id: appId, path: workspaceRoot }),
      });
      const result: unknown = await response.json();
      if (!response.ok || !isRecord(result) || result.success !== true) {
        throw new Error("The selected application could not open this workspace.");
      }
      setOpenWithMenuOpen(false);
      setOpenWithError(null);
    } catch (cause) {
      setOpenWithError(
        errorMessage(cause, "The selected application could not open this workspace."),
      );
    }
  };

  // Toggle fullscreen mode
  const toggleFullscreen = () => {
    setIsFullscreen((prev) => !prev);
  };

  // Start editing a tab title
  const startEditTabTitle = (tabId: string) => {
    const tab = openTabs.find((t) => t.id === tabId);
    if (!tab) return;
    setTabTitleDraft(tab.label);
    setEditingTabId(tabId);
  };

  const finishEditTabTitle = () => {
    if (!editingTabId) return;
    setOpenTabs((current) =>
      current.map((t) => (t.id === editingTabId ? { ...t, label: tabTitleDraft || t.label } : t)),
    );
    setEditingTabId(null);
    setTabTitleDraft("");
  };

  const cancelEditTabTitle = () => {
    setEditingTabId(null);
    setTabTitleDraft("");
  };

  // Get tabs grouped by pane
  const tabsByPane = useMemo(() => {
    const panes: OpenTab[][] = Array.from({ length: paneCount }, () => []);
    for (const tab of openTabs) {
      const pane = paneAssignments.get(tab.id) ?? 0;
      if (pane >= 0 && pane < paneCount) panes[pane].push(tab);
    }
    return panes;
  }, [openTabs, paneAssignments, paneCount]);
  // Resizable panel width state
  const [panelWidth, setPanelWidth] = useState(DEFAULT_PANEL_WIDTH);
  const [isResizing, setIsResizing] = useState(false);
  const resizeHandleRef = useRef<HTMLDivElement | null>(null);
  const resizeStartRef = useRef<{ mouseX: number; startWidth: number } | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const currentWidthRef = useRef<number>(panelWidth);

  // The selected workspace changes the ownership boundary for this cached
  // tree, so clear its local previews before loading the next workspace.
  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    currentWidthRef.current = panelWidth;
  }, [panelWidth]);

  // Load saved width on mount
  useEffect(() => {
    const currentWidth = localStorage.getItem(PANEL_WIDTH_STORAGE_KEY);
    const legacyWidth = localStorage.getItem(LEGACY_PANEL_WIDTH_STORAGE_KEY);
    const savedWidth = currentWidth ?? legacyWidth;
    if (savedWidth) {
      const parsed = parseFloat(savedWidth);
      if (!isNaN(parsed) && parsed >= MIN_PANEL_WIDTH && parsed <= MAX_PANEL_WIDTH) {
        // The previous 28rem default made this panel look like a narrow
        // utility drawer. Preserve explicit user sizing, but upgrade that
        // old default to the new workbench width.
        const migrated = currentWidth === null && parsed === 28 ? DEFAULT_PANEL_WIDTH : parsed;
        queueMicrotask(() => {
          setPanelWidth(migrated);
          currentWidthRef.current = migrated;
        });
      }
    }
  }, []);

  // Save width on change
  useEffect(() => {
    localStorage.setItem(PANEL_WIDTH_STORAGE_KEY, String(panelWidth));
  }, [panelWidth]);

  // Handle high-performance resize drag without React re-render bottleneck
  useEffect(() => {
    let animationFrameId: number | null = null;

    const handleMouseMove = (event: MouseEvent) => {
      if (!isResizing || !resizeStartRef.current) return;

      const mouseX = event.clientX;
      if (animationFrameId !== null) {
        cancelAnimationFrame(animationFrameId);
      }

      animationFrameId = requestAnimationFrame(() => {
        if (!resizeStartRef.current) return;
        const deltaX = resizeStartRef.current.mouseX - mouseX;
        const deltaRem = deltaX / 16; // Convert px delta to rem
        const rawWidth = resizeStartRef.current.startWidth + deltaRem;
        const maxAllowedRem = Math.min(MAX_PANEL_WIDTH, (window.innerWidth * 0.8) / 16);
        const clampedWidth = Math.min(
          Math.max(rawWidth, MIN_PANEL_WIDTH),
          Math.max(MIN_PANEL_WIDTH, maxAllowedRem),
        );

        currentWidthRef.current = clampedWidth;
        if (panelRef.current) {
          panelRef.current.style.width = `${clampedWidth}rem`;
        }
      });
    };

    const handleMouseUp = () => {
      if (animationFrameId !== null) {
        cancelAnimationFrame(animationFrameId);
        animationFrameId = null;
      }
      setIsResizing(false);
      resizeStartRef.current = null;
      setPanelWidth(currentWidthRef.current);
    };

    if (isResizing) {
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
      document.addEventListener("mousemove", handleMouseMove, { passive: true });
      document.addEventListener("mouseup", handleMouseUp);
    }

    return () => {
      if (animationFrameId !== null) {
        cancelAnimationFrame(animationFrameId);
      }
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      document.removeEventListener("mousemove", handleMouseMove);
      document.removeEventListener("mouseup", handleMouseUp);
    };
  }, [isResizing]);

  const handleResizeStart = (event: ReactMouseEvent) => {
    event.preventDefault();
    resizeStartRef.current = {
      mouseX: event.clientX,
      startWidth: currentWidthRef.current,
    };
    setIsResizing(true);
  };

  return (
    <aside
      ref={panelRef}
      aria-label="DeepSpace side panel"
      data-testid="deepspace-side-panel"
      className={`deepspace-side-panel border-border-subtle bg-surface-2 relative flex h-full max-w-full min-w-0 shrink-0 flex-col overflow-hidden ${
        isFullscreen ? "rounded-lg border-0" : "rounded-xl border"
      } ${
        isResizing
          ? "transition-none"
          : "transition-[width,transform,opacity] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
      } ${closing ? "pointer-events-none translate-x-full border-transparent opacity-0" : "translate-x-0 opacity-100"}`}
      style={{
        width: closing ? "0px" : isFullscreen ? "100%" : `min(${panelWidth}rem, 100%)`,
        maxWidth: "100%",
        willChange: isResizing ? "width" : "width, transform, opacity",
      }}
    >
      {/* Resize handle slider on the left edge */}
      {!isFullscreen ? (
        <div
          ref={resizeHandleRef}
          onMouseDown={handleResizeStart}
          className={`group absolute top-0 bottom-0 -left-1.5 z-30 flex w-3 cursor-col-resize items-center justify-center transition-colors select-none ${
            isResizing ? "bg-primary/20" : "hover:bg-primary/10"
          }`}
          aria-label="Resize panel"
          title="Drag to resize panel"
        >
          <div
            className={`h-full w-[2px] transition-colors ${
              isResizing
                ? "bg-primary shadow-[0_0_8px_rgba(var(--primary),0.8)]"
                : "group-hover:bg-primary/70 bg-transparent"
            }`}
          />
        </div>
      ) : null}

      <TabBar
        tabs={openTabs}
        activeTabId={userActiveTabId}
        onTabSwitch={switchTab}
        onTabClose={closeTab}
        onAddTab={(type, startNewTerminal) => addTab(type, undefined, startNewTerminal)}
        tabPickerOpen={tabPickerOpen}
        onTabPickerToggle={() => setTabPickerOpen((value) => !value)}
        onTabPickerClose={() => setTabPickerOpen(false)}
        paneCount={paneCount}
        onToggleSplit={splitActiveTab}
        splitDirection={splitDirection}
        onToggleSplitDirection={() =>
          setSplitDirection((value) => (value === "horizontal" ? "vertical" : "horizontal"))
        }
        isFullscreen={isFullscreen}
        onToggleFullscreen={toggleFullscreen}
        editingTabId={editingTabId}
        tabTitleDraft={tabTitleDraft}
        onEditTabTitleChange={setTabTitleDraft}
        onStartEditTabTitle={startEditTabTitle}
        onFinishEditTabTitle={finishEditTabTitle}
        onCancelEditTabTitle={cancelEditTabTitle}
      />

      <div
        className="min-h-0 flex-1 overflow-hidden"
        style={{
          display: "flex",
          flexDirection: splitDirection === "horizontal" ? "row" : "column",
        }}
      >
        {tabsByPane.map((paneTabs, paneIndex) => {
          const paneTabId = activeTabByPane.get(paneIndex) ?? paneTabs[0]?.id;
          const paneTab = paneTabs.find((entry) => entry.id === paneTabId) ?? paneTabs[0];
          if (!paneTab) {
            return (
              <div
                key={paneIndex}
                className="border-border-subtle/50 flex min-h-0 min-w-0 flex-1 items-center justify-center border-r"
              >
                <span className="text-muted-foreground text-xs">Open a tab in this pane.</span>
              </div>
            );
          }
          return (
            <div
              key={paneIndex}
              className="deepspace-workbench-surface border-border-subtle/50 flex min-h-0 min-w-0 flex-1 flex-col border-r last:border-0"
              role="tabpanel"
              id={`deepspace-side-panel-panel-${paneTab.id}`}
              aria-labelledby={`deepspace-side-panel-tab-${paneTab.id}`}
              tabIndex={0}
            >
              {paneTab.type === "start" ? (
                <div className="flex h-full min-h-0 w-full items-center justify-center overflow-y-auto p-5 sm:p-8">
                  <div className="w-full max-w-[24rem]">
                    <div className="mb-7 text-center">
                      <div className="border-border-subtle bg-surface-1 text-muted-foreground mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full border">
                        <LayoutGrid size={21} />
                      </div>
                      <h2 className="text-sm font-semibold">Start</h2>
                      <p className="text-muted-foreground mt-1 text-xs">
                        Choose a workspace surface to begin.
                      </p>
                    </div>
                    <DeepSpaceStartCards
                      disabled={!conversationId}
                      onOpenFiles={() => addTab("files")}
                      onOpenTerminal={(shell) => {
                        setActiveTerminalShell(shell);
                        addTab("terminal", undefined, true);
                      }}
                      onOpenBrowser={() => addTab("browser")}
                      onOpenMoreTools={() => setTabPickerOpen(true)}
                    />
                  </div>
                </div>
              ) : null}
              {paneTab.type === "files" ? (
                <FilesTab
                  key={`${conversationId ?? "no-conversation"}:${workspace?.id ?? "default"}:${paneTab.id}`}
                  conversationId={conversationId}
                  workspace={workspace}
                  onFileOpen={(file, workspaceRoot) => openFileTab(file, workspaceRoot)}
                />
              ) : null}
              {paneTab.type === "file" && paneTab.file ? (
                <FileReviewTab
                  key={`${paneTab.id}:${paneTab.preferDiff ? "diff" : "file"}`}
                  conversationId={conversationId}
                  file={paneTab.file}
                  workspaceRoot={paneTab.workspaceRoot ?? workspace?.path ?? ""}
                  diffStats={lookupDiffForPath(paneTab.file.path)}
                  initialMode={
                    paneTab.preferDiff && lookupDiffForPath(paneTab.file.path) ? "diff" : "file"
                  }
                  openWithError={openWithError}
                  onOpenWith={(button, workspaceRoot) =>
                    void openWithWorkspace(button, workspaceRoot)
                  }
                  onRefresh={async () => {
                    if (!conversationId) return;
                    const file = await readWorkspaceFileForPreview(
                      conversationId,
                      paneTab.file!.path,
                    );
                    setOpenTabs((current) =>
                      current.map((entry) =>
                        entry.id === paneTab.id ? { ...entry, file } : entry,
                      ),
                    );
                  }}
                  reviewComments={reviewComments}
                  onAddReviewComment={onAddReviewComment}
                />
              ) : null}
              {paneTab.type === "terminal" ? (
                <TerminalTab
                  key={`${conversationId ?? "no-conversation"}:${paneTab.id}`}
                  conversationId={conversationId}
                  initialShell={activeTerminalShell}
                  startSession={paneTab.startTerminal}
                />
              ) : null}
              {paneTab.type === "browser" ? (
                <BrowserTab
                  key={`${conversationId ?? "no-conversation"}:${paneTab.id}`}
                  conversationId={conversationId}
                  viewId={paneTab.id}
                />
              ) : null}
              {paneTab.type === "jobs" ? (
                <DeepSpaceJobsPanel key={paneTab.id} conversationId={conversationId} />
              ) : null}
              {paneTab.type === "workflows" ? (
                <WorkflowsTab key={paneTab.id} conversationId={conversationId} />
              ) : null}
              {paneTab.type === "trajectory" ? (
                <TrajectoryTab key={paneTab.id} conversationId={conversationId} />
              ) : null}
              {paneTab.type === "deliverables" ? (
                <DeliverablesTab
                  key={paneTab.id}
                  conversationId={conversationId}
                  fileDiffs={fileDiffs}
                  onOpenFile={(path) => void openPathInReview(path, false)}
                />
              ) : null}
              {paneTab.type === "mcp_events" ? <DeepSpaceMCPEventsPanel key={paneTab.id} /> : null}
              {paneTab.type === "preview" && paneTab.preview ? (
                <PreviewPanelTab
                  key={`${paneTab.id}:${paneTab.preview.id}`}
                  preview={paneTab.preview}
                  onVisualBlockChange={onVisualBlockChange}
                  onSaveVisualArtifact={onSaveVisualArtifact}
                  reviewComments={reviewComments}
                  onAddReviewComment={onAddReviewComment}
                  onPreviewContentChange={(content) => {
                    setOpenTabs((current) =>
                      current.map((entry) =>
                        entry.id === paneTab.id && entry.preview
                          ? { ...entry, preview: { ...entry.preview, content } }
                          : entry,
                      ),
                    );
                  }}
                />
              ) : null}
              {paneTab.type !== "file" &&
              paneTab.type !== "preview" &&
              !BUILTIN_PANEL_TAB_IDS.includes(paneTab.type) ? (
                <SlotPanel slot="panel-tab" activeTab={paneTab.type} />
              ) : null}
            </div>
          );
        })}
      </div>

      {/* The menu contains only applications verified by the local host. */}
      {openWithMenuOpen && openWithMenuPosition && (
        <OpenWithDropdown
          open={openWithMenuOpen}
          position={openWithMenuPosition}
          apps={openWithApps}
          loading={openWithLoading}
          error={openWithError}
          onAppSelect={launchWithApp}
          onClose={() => setOpenWithMenuOpen(false)}
        />
      )}
    </aside>
  );
}

/** Compact workbench tabs with pinned controls and an overflow-safe tab picker. */
