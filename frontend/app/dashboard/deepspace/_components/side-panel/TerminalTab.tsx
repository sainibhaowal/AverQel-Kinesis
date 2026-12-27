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

export interface TerminalTabProps {
  /** The conversation whose terminal sessions are shown. */
  conversationId: string | null;
  /** The shell a new session runs under when the tab opens. */
  initialShell?: TerminalShell;
  /** Whether the tab opens a session of its own when it appears. */
  startSession?: boolean;
}

export interface TerminalListing {
  /** The request the listing belongs to; a newer request hides this listing. */
  key: string;
  sessions: TerminalSession[];
  error: string | null;
}

export interface NewTerminalMenuProps {
  /** Shells the host can start for a new session. */
  options: TerminalShellOption[];
  /** Whether creating a session is currently unavailable. */
  disabled: boolean;
  /** Called after the user chooses which shell to start. */
  onCreate: (shell: TerminalShell) => void;
  /** Reloads the list of terminal sessions. */
  onRefresh: () => void;
  /** Whether the session list is currently loading. */
  refreshDisabled: boolean;
}

/** The pinned add-tab button for browser-style terminal session tabs. */
export function NewTerminalMenu({
  options,
  disabled,
  onCreate,
  onRefresh,
  refreshDisabled,
}: NewTerminalMenuProps) {
  const [open, setOpen] = useState(false);
  const [menuPosition, setMenuPosition] = useState<{
    top: number;
    left: number;
    maxHeight: number;
    maxWidth: number;
  } | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    const close = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!rootRef.current?.contains(target) && !menuRef.current?.contains(target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  useEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const anchor = triggerRef.current?.getBoundingClientRect();
      const menu = menuRef.current?.getBoundingClientRect();
      if (!anchor || !menu) return;
      setMenuPosition(
        positionFloatingMenu(
          anchor,
          menu,
          { width: window.innerWidth, height: window.innerHeight },
          "bottom",
        ),
      );
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      requestAnimationFrame(() => itemRefs.current[0]?.focus());
    }
  }, [open, options.length]);

  const closeMenu = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };

  const focusItem = (index: number) => {
    const normalized = (index + options.length + 1) % (options.length + 1);
    itemRefs.current[normalized]?.focus();
  };

  return (
    <div ref={rootRef} className="shrink-0">
      <button
        ref={triggerRef}
        type="button"
        aria-label="Open a new terminal"
        title="Open a new terminal"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => {
          setMenuPosition(null);
          setOpen((current) => !current);
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
          } else if (event.key === "Escape") {
            closeMenu();
          }
        }}
        className="border-border-subtle bg-surface-1 text-foreground hover:bg-surface-2 focus-visible:ring-primary/50 inline-flex h-7 w-7 items-center justify-center rounded-lg border transition outline-none focus-visible:ring-1 disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Plus size={14} />
        <span className="sr-only">New terminal</span>
      </button>
      {open && !disabled && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              aria-label="Choose a terminal shell"
              style={{
                position: "fixed",
                top: menuPosition?.top ?? 0,
                left: menuPosition?.left ?? 0,
                minWidth: 96,
                maxHeight: menuPosition?.maxHeight,
                maxWidth: menuPosition?.maxWidth,
                overflowY: "auto",
                visibility: menuPosition ? "visible" : "hidden",
              }}
              className="border-border-subtle bg-surface-1 z-[1000] overflow-hidden rounded-md border p-1 shadow-xl"
            >
              {options.map((option, index) => (
                <button
                  key={option.id}
                  ref={(element) => {
                    itemRefs.current[index] = element;
                  }}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    onCreate(option.id);
                    closeMenu();
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowDown") {
                      event.preventDefault();
                      focusItem(index + 1);
                    } else if (event.key === "ArrowUp") {
                      event.preventDefault();
                      focusItem(index - 1);
                    } else if (event.key === "Escape") {
                      event.preventDefault();
                      closeMenu();
                    }
                  }}
                  className="text-foreground hover:bg-surface-2 block w-full rounded-sm px-2 py-1 text-left text-[11px] transition"
                >
                  New {option.label} terminal
                </button>
              ))}
              <div role="separator" className="border-border-subtle my-1 border-t" />
              <button
                ref={(element) => {
                  itemRefs.current[options.length] = element;
                }}
                type="button"
                role="menuitem"
                disabled={refreshDisabled}
                onClick={() => {
                  onRefresh();
                  closeMenu();
                }}
                onKeyDown={(event) => {
                  if (event.key === "ArrowDown") {
                    event.preventDefault();
                    focusItem(options.length + 1);
                  } else if (event.key === "ArrowUp") {
                    event.preventDefault();
                    focusItem(options.length - 1);
                  } else if (event.key === "Escape") {
                    event.preventDefault();
                    closeMenu();
                  }
                }}
                className="text-foreground hover:bg-surface-2 flex w-full items-center gap-2 rounded-sm px-2 py-1 text-left text-[11px] transition disabled:cursor-not-allowed disabled:opacity-40"
              >
                <RefreshCw size={12} />
                Refresh sessions
              </button>
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

/**
 * The terminal sessions of one conversation.
 *
 * The selected session is attached to a real xterm.js terminal over the
 * session's authenticated PTY stream.
 */
export function TerminalTab({ conversationId, initialShell, startSession }: TerminalTabProps) {
  const [listing, setListing] = useState<TerminalListing | null>(null);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [shell, setShell] = useState<TerminalShell>(initialShell ?? "bash");
  const [shellCapabilities, setShellCapabilities] = useState<{
    conversationId: string;
    shells: TerminalShellOption[];
    defaultShell: TerminalShell | null;
  } | null>(null);
  const [creating, setCreating] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);
  // A tab that opens a session of its own waits for it before it reads the
  // conversation's sessions, so the list never races the new session.
  const [started, setStarted] = useState(!startSession);

  const requestKey = `${conversationId ?? ""}#${refreshToken}`;
  const currentShellCapabilities =
    shellCapabilities?.conversationId === conversationId ? shellCapabilities : null;
  const shellOptions = currentShellCapabilities?.shells ?? [];
  const shellsLoaded = currentShellCapabilities !== null;

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    void (async () => {
      try {
        const capabilities = await listTerminalShells(conversationId);
        if (cancelled) return;
        setShellCapabilities({ conversationId, ...capabilities });
        setShell((current) => {
          if (initialShell && capabilities.shells.some((option) => option.id === initialShell)) {
            return initialShell;
          }
          return capabilities.defaultShell ?? capabilities.shells[0]?.id ?? current;
        });
      } catch (cause) {
        if (!cancelled) {
          setActionError(errorMessage(cause, "The available terminal shells could not be loaded."));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, initialShell]);

  useEffect(() => {
    if (!conversationId || !started) return;
    const key = `${conversationId}#${refreshToken}`;
    let cancelled = false;
    void (async () => {
      try {
        const listed = await listTerminals(conversationId);
        if (cancelled) return;
        setListing({ key, sessions: listed, error: null });
        setActiveSessionId((current) => current ?? listed[0]?.session_id ?? null);
      } catch (cause) {
        if (cancelled) return;
        setListing({
          key,
          sessions: [],
          error: errorMessage(cause, "The terminal sessions could not be loaded."),
        });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshToken, started]);

  // The tab opens a session of its own when the user asked for a terminal
  // from the start cards, so the card does what its name says.
  useEffect(() => {
    if (!startSession || !conversationId || !shellsLoaded) return;
    let cancelled = false;
    void (async () => {
      try {
        const opened = await openTerminal(conversationId, initialShell ?? shell);
        if (cancelled) return;
        setActiveSessionId(opened.session_id);
        setActionError(null);
      } catch (cause) {
        if (cancelled) return;
        setActionError(errorMessage(cause, "The terminal session could not be opened."));
      } finally {
        if (!cancelled) setStarted(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId, initialShell, shell, shellsLoaded, startSession]);

  const currentListing = listing?.key === requestKey ? listing : null;
  const sessions = currentListing?.sessions ?? [];
  const activeSession = sessions.find((session) => session.session_id === activeSessionId);
  const loading = currentListing === null && Boolean(conversationId);
  const error = currentListing?.error ?? actionError;

  const selectSession = (sessionId: string) => {
    setActiveSessionId(sessionId);
    setActionError(null);
  };

  const createSession = async (requestedShell = shell) => {
    if (!conversationId) return;
    setCreating(true);
    try {
      const opened = await openTerminal(conversationId, requestedShell);
      setListing((current) => {
        const base =
          current && current.key === requestKey
            ? current
            : { key: requestKey, sessions: [], error: null };
        return {
          ...base,
          sessions: [
            ...base.sessions,
            {
              session_id: opened.session_id,
              shell: opened.shell,
              pty: opened.pty,
              cwd: opened.cwd,
              created_at: new Date().toISOString(),
              idle_seconds: 0,
            },
          ],
        };
      });
      setActiveSessionId(opened.session_id);
      setActionError(null);
    } catch (cause) {
      setActionError(errorMessage(cause, "The terminal session could not be opened."));
    } finally {
      setCreating(false);
    }
  };

  const closeSession = async (session: TerminalSession) => {
    if (!conversationId) return;
    try {
      await closeTerminal(conversationId, session.session_id);
      const closedIndex = sessions.findIndex((item) => item.session_id === session.session_id);
      const remainingSessions = sessions.filter((item) => item.session_id !== session.session_id);
      setListing((current) =>
        current
          ? {
              ...current,
              sessions: current.sessions.filter((item) => item.session_id !== session.session_id),
            }
          : current,
      );
      if (activeSessionId === session.session_id) {
        const nextIndex = Math.min(Math.max(0, closedIndex), remainingSessions.length - 1);
        setActiveSessionId(remainingSessions[nextIndex]?.session_id ?? null);
      }
      setActionError(null);
    } catch (cause) {
      setActionError(errorMessage(cause, "The terminal session could not be closed."));
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-border-subtle flex min-w-0 shrink-0 items-center gap-1 border-b px-2 py-1.5">
        <div
          role="tablist"
          aria-label="Terminal sessions"
          className="scrollbar-hide flex min-w-0 flex-1 items-center gap-1 overflow-x-auto whitespace-nowrap"
        >
          {sessions.map((session) => (
            <div
              key={session.session_id}
              className={`flex shrink-0 items-center gap-0.5 rounded-lg border px-1 py-0.5 text-[11px] ${
                activeSessionId === session.session_id
                  ? "border-border-subtle bg-surface-1 text-foreground"
                  : "text-muted-foreground hover:bg-surface-1 border-transparent"
              }`}
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeSessionId === session.session_id}
                onClick={() => selectSession(session.session_id)}
                title={`${session.shell} terminal`}
                className="min-w-0 truncate px-1.5 py-1 text-left"
              >
                {session.shell}
              </button>
              <button
                type="button"
                onClick={() => void closeSession(session)}
                aria-label={`Close ${session.shell} terminal tab`}
                title={`Close ${session.shell} terminal tab`}
                className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-md p-1 transition"
              >
                <X size={11} />
              </button>
            </div>
          ))}
        </div>
        <NewTerminalMenu
          options={shellOptions}
          disabled={creating || !conversationId || !shellsLoaded || !shellOptions.length}
          onCreate={(nextShell) => void createSession(nextShell)}
          onRefresh={() => setRefreshToken((token) => token + 1)}
          refreshDisabled={loading}
        />
      </div>

      {error ? (
        <p
          role="alert"
          className="mx-3 mb-2 rounded-lg border border-rose-300/15 bg-rose-300/[0.06] px-2 py-1.5 text-[10px] leading-4 text-rose-200"
        >
          {error}
        </p>
      ) : null}

      {conversationId && activeSessionId ? (
        <DeepSpaceTerminal
          key={activeSessionId}
          conversationId={conversationId}
          sessionId={activeSessionId}
          initialCwd={activeSession?.cwd}
        />
      ) : (
        <div className="text-muted-foreground flex min-h-0 flex-1 items-center justify-center px-4 text-center text-[11px]">
          Select a terminal session or open a new one.
        </div>
      )}
    </div>
  );
}

/**
 * Whether a host may be framed without the user's permission.
 *
 * Loopback hosts and the app's own origin are allowed; every other host needs
 * the explicit "Allow external sites" confirmation.
 */
