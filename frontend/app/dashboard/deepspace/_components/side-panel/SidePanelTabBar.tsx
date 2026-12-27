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

export function TabBar({
  tabs,
  activeTabId,
  onTabSwitch,
  onTabClose,
  onAddTab,
  tabPickerOpen,
  onTabPickerToggle,
  onTabPickerClose,
  paneCount,
  onToggleSplit,
  splitDirection,
  onToggleSplitDirection,
  isFullscreen,
  onToggleFullscreen,
  editingTabId,
  tabTitleDraft,
  onEditTabTitleChange,
  onStartEditTabTitle,
  onFinishEditTabTitle,
  onCancelEditTabTitle,
}: {
  tabs: OpenTab[];
  activeTabId: string;
  onTabSwitch: (tabId: string) => void;
  onTabClose: (tabId: string) => void;
  onAddTab: (type: DeepSpaceSidePanelTab, startNewTerminal?: boolean) => void;
  tabPickerOpen: boolean;
  onTabPickerToggle: () => void;
  onTabPickerClose: () => void;
  paneCount: number;
  onToggleSplit: () => void;
  splitDirection: "horizontal" | "vertical";
  onToggleSplitDirection: () => void;
  isFullscreen: boolean;
  onToggleFullscreen: () => void;
  editingTabId: string | null;
  tabTitleDraft: string;
  onEditTabTitleChange: (value: string) => void;
  onStartEditTabTitle: (tabId: string) => void;
  onFinishEditTabTitle: () => void;
  onCancelEditTabTitle: () => void;
}) {
  const icons: Record<
    DeepSpaceSidePanelTab | "file" | "preview",
    React.ComponentType<{ size?: number; className?: string }>
  > = {
    start: LayoutGrid,
    files: FolderTree,
    terminal: SquareTerminal,
    browser: Globe,
    jobs: Briefcase,
    workflows: GitBranch,
    trajectory: History,
    deliverables: Package,
    mcp_events: Radio,
    file: FileCode,
    preview: FileCode,
  };
  const menuTabs: DeepSpaceSidePanelTab[] = [
    "start",
    "files",
    "terminal",
    "browser",
    "jobs",
    "workflows",
    "trajectory",
    "deliverables",
    "mcp_events",
  ];

  return (
    <div className="deepspace-workbench-tabbar border-border-subtle relative flex min-w-0 items-center gap-1 border-b px-2 py-1.5">
      <SlotOutlet slot="toolbar" className="flex shrink-0 items-center gap-1" />
      <div
        role="tablist"
        aria-label="Workspace tabs"
        className="scrollbar-hide flex min-w-0 flex-1 items-center gap-1 overflow-x-auto"
      >
        {tabs.map((tab) => {
          const Icon = icons[tab.type];
          const isActive = tab.id === activeTabId;
          const isEditing = editingTabId === tab.id;
          return (
            <div
              key={tab.id}
              className={`flex shrink-0 items-center gap-0.5 rounded-lg border px-1 ${isActive ? "border-border-subtle bg-surface-1 text-foreground" : "text-muted-foreground hover:bg-surface-1 border-transparent"}`}
            >
              {isEditing ? (
                <input
                  autoFocus
                  aria-label="Tab title"
                  value={tabTitleDraft}
                  onChange={(event) => onEditTabTitleChange(event.target.value)}
                  onBlur={onFinishEditTabTitle}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") onFinishEditTabTitle();
                    if (event.key === "Escape") onCancelEditTabTitle();
                  }}
                  className="w-28 bg-transparent px-2 py-1 text-[11px] outline-none"
                />
              ) : (
                <button
                  type="button"
                  role="tab"
                  id={`deepspace-side-panel-tab-${tab.id}`}
                  aria-selected={isActive}
                  aria-controls={`deepspace-side-panel-panel-${tab.id}`}
                  onClick={() => onTabSwitch(tab.id)}
                  onDoubleClick={() => onStartEditTabTitle(tab.id)}
                  title={tab.label}
                  className="inline-flex max-w-52 shrink-0 items-center gap-1.5 px-2 py-1.5 text-[11px] font-medium whitespace-nowrap"
                >
                  <Icon size={13} className="shrink-0" />
                  <span className="max-w-40 truncate">{tab.label}</span>
                </button>
              )}
              <button
                type="button"
                aria-label={`Close ${tab.label} tab`}
                title={`Close ${tab.label}`}
                onClick={() => onTabClose(tab.id)}
                className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-md p-1"
              >
                <X size={11} />
              </button>
            </div>
          );
        })}
      </div>

      <div className="border-border-subtle flex shrink-0 items-center gap-1 border-l pl-1">
        <button
          type="button"
          aria-label={paneCount > 1 ? "Close split view" : "Split active tab"}
          title={paneCount > 1 ? "Close split view" : "Split active tab"}
          aria-pressed={paneCount > 1}
          onClick={onToggleSplit}
          className={`rounded-md p-1.5 transition ${paneCount > 1 ? "bg-surface-1 text-foreground" : "text-muted-foreground hover:bg-surface-1 hover:text-foreground"}`}
        >
          <Layout size={14} />
        </button>
        {paneCount > 1 ? (
          <button
            type="button"
            aria-label="Switch split orientation"
            title="Switch split orientation"
            onClick={onToggleSplitDirection}
            className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5"
          >
            {splitDirection === "horizontal" ? <LayoutList size={14} /> : <Layout size={14} />}
          </button>
        ) : null}
        <button
          type="button"
          aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
          title={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
          aria-pressed={isFullscreen}
          onClick={onToggleFullscreen}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5"
        >
          {isFullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
        </button>
        <button
          type="button"
          aria-label="Open a workspace tab"
          title="Open a workspace tab"
          aria-haspopup="menu"
          aria-expanded={tabPickerOpen}
          onClick={onTabPickerToggle}
          className="text-muted-foreground hover:bg-surface-1 hover:text-foreground rounded-md p-1.5"
        >
          <Plus size={14} />
        </button>
      </div>

      {tabPickerOpen ? (
        <>
          <button
            className="fixed inset-0 z-40 cursor-default"
            aria-label="Close tab menu"
            onClick={onTabPickerClose}
          />
          <div
            role="menu"
            aria-label="Open workspace tab"
            className="border-border-subtle bg-surface-1 absolute top-full right-2 z-50 mt-1 w-56 rounded-lg border p-1 shadow-xl"
          >
            {menuTabs.map((type) => {
              const Icon = icons[type];
              return (
                <button
                  key={type}
                  type="button"
                  role="menuitem"
                  onClick={() => onAddTab(type, type === "terminal")}
                  className="text-foreground hover:bg-surface-2 flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-xs"
                >
                  <Icon size={14} className="text-muted-foreground" />
                  <span>{TAB_LABELS[type]}</span>
                </button>
              );
            })}
          </div>
        </>
      ) : null}
    </div>
  );
}

export type { DeepSpaceSidePanelTab } from "./side-panel-shared";
