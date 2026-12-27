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

export function isDefaultAllowedHost(url: URL, appOrigin: string): boolean {
  const host = url.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  if (LOOPBACK_HOSTS.has(host)) return true;
  return Boolean(appOrigin) && url.origin === appOrigin;
}

/** Whether the deployment runs a browser runtime the panel can drive. */
export type BrowserRuntimeStatus = "checking" | "ready" | "unavailable";

/** What the panel knows about the deployment's browser runtime. */
export interface BrowserRuntimeState {
  /** Whether the runtime is ready, still being checked, or absent. */
  status: BrowserRuntimeStatus;
  /** Why the runtime is absent, when it is absent. */
  reason: string | null;
  /** The page the browser showed when the tab opened. */
  page: BrowserPageState | null;
}

export interface BrowserTabProps {
  /** The conversation whose browser session is driven. */
  conversationId: string | null;
  /** Stable native browser page key for this conversation tab. */
  viewId: string;
}

/**
 * The in-app browser.
 *
 * A deployment with a browser runtime drives a real browser: the tab opens a
 * page, shows the browser's own screenshot of it, and the navigation buttons
 * move through the browser's own history.  A deployment without one keeps the
 * embedded view and says why, because a page the runtime cannot open is
 * still worth showing.
 */
export function BrowserTab({ conversationId, viewId }: BrowserTabProps) {
  const [runtime, setRuntime] = useState<BrowserRuntimeState>({
    status: "checking",
    reason: null,
    page: null,
  });

  useEffect(() => {
    if (!conversationId || window.electron?.browserView) return;
    let cancelled = false;
    void (async () => {
      try {
        const opened = await openBrowserSession(conversationId);
        if (cancelled) return;
        setRuntime({ status: "ready", reason: null, page: opened });
      } catch (cause) {
        if (cancelled) return;
        setRuntime({
          status: "unavailable",
          reason: errorMessage(cause, "This deployment has no browser runtime."),
          page: null,
        });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  if (typeof window !== "undefined" && window.electron?.browserView) {
    return <ElectronBrowser viewId={viewId} conversationId={conversationId} />;
  }
  if (!conversationId) {
    return <EmbeddedBrowser notice="Open a conversation to browse with it." />;
  }
  if (runtime.status === "ready") {
    return <RuntimeBrowser conversationId={conversationId} initialPage={runtime.page} />;
  }
  return <EmbeddedBrowser notice={runtime.status === "unavailable" ? runtime.reason : null} />;
}

export interface RuntimeBrowserProps {
  /** The conversation whose browser session is driven. */
  conversationId: string;
  /** The page the browser showed when the tab opened. */
  initialPage: BrowserPageState | null;
}

/** A native Chromium surface embedded in the Electron desktop panel. */
export function ElectronBrowser({
  viewId,
  conversationId,
}: {
  viewId: string;
  conversationId: string | null;
}) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const addressRef = useRef<HTMLInputElement | null>(null);
  const [urlInput, setUrlInput] = useState("");
  const [state, setState] = useState<ElectronBrowserViewState>({
    viewId,
    url: "about:blank",
    title: "",
    loading: false,
    canGoBack: false,
    canGoForward: false,
    error: null,
  });
  const [error, setError] = useState<string | null>(null);
  const bridge = typeof window === "undefined" ? undefined : window.electron?.browserView;

  useEffect(() => {
    const host = hostRef.current;
    const browser = window.electron?.browserView;
    if (!host || !browser) return;

    let mounted = true;
    let frame = 0;
    let previous = "";
    const updateBounds = () => {
      if (!mounted) return;
      const rect = host.getBoundingClientRect();
      const next = [rect.left, rect.top, rect.width, rect.height]
        .map((value) => Math.round(value))
        .join(":");
      if (next !== previous && rect.width > 0 && rect.height > 0) {
        previous = next;
        void browser
          .show(viewId, { x: rect.left, y: rect.top, width: rect.width, height: rect.height })
          .then((current) => {
            if (!mounted) return;
            setState(current);
            if (current.url !== "about:blank" && document.activeElement !== addressRef.current) {
              setUrlInput(current.url);
            }
          })
          .catch((cause: unknown) => {
            if (mounted) setError(errorMessage(cause, "The desktop browser could not be opened."));
          });
      }
      frame = window.requestAnimationFrame(updateBounds);
    };

    const syncStorage = (targetUrl: string) => {
      if (!conversationId || typeof browser.exportState !== "function") return;
      if (!targetUrl.startsWith("http://") && !targetUrl.startsWith("https://")) return;
      void browser
        .exportState(viewId)
        .then((exported) => {
          if (
            exported &&
            (exported.active_url ||
              exported.text_snapshot ||
              exported.screenshot_base64 ||
              exported.cookies.length > 0 ||
              exported.origins.length > 0)
          ) {
            return syncBrowserStorageState(conversationId, {
              ...exported,
              active_url: exported.active_url ?? targetUrl,
            });
          }
          return undefined;
        })
        .catch(() => {
          // Best-effort login sync; never block desktop browsing.
        });
    };

    const unsubscribe = browser.onState((next) => {
      if (!mounted || next.viewId !== viewId) return;
      setState(next);
      setError(next.error);
      if (next.url !== "about:blank" && document.activeElement !== addressRef.current) {
        setUrlInput(next.url);
      }
      if (!next.loading) {
        syncStorage(next.url);
      }
    });
    const observer = new ResizeObserver(updateBounds);
    observer.observe(host);
    window.addEventListener("resize", updateBounds);
    frame = window.requestAnimationFrame(updateBounds);

    return () => {
      mounted = false;
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", updateBounds);
      unsubscribe();
      void browser.hide(viewId);
    };
  }, [conversationId, viewId]);

  const navigate = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const raw = urlInput.trim();
    if (!raw || !bridge) return;
    const normalized = /^(https?):\/\//i.test(raw)
      ? raw
      : /^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:\/|$)/i.test(raw)
        ? `http://${raw}`
        : `https://${raw}`;
    try {
      const parsed = new URL(normalized);
      if (
        (parsed.protocol !== "https:" && parsed.protocol !== "http:") ||
        parsed.username ||
        parsed.password
      ) {
        setError("Only HTTP and HTTPS addresses can be opened.");
        return;
      }
      setError(null);
      void bridge
        .navigate(viewId, parsed.toString())
        .then(setState)
        .catch((cause: unknown) => {
          setError(errorMessage(cause, "That page could not be opened."));
        });
    } catch {
      setError("Enter a valid website address.");
    }
  };

  const isBlank = state.url === "about:blank";
  return (
    <div className="bg-surface-0 text-foreground flex h-full min-h-0 flex-col">
      <div className="border-border-subtle bg-surface-1 flex items-center gap-1.5 border-b p-2">
        <button
          type="button"
          aria-label="Go back"
          title="Go back"
          disabled={!state.canGoBack || state.loading}
          onClick={() => {
            if (!bridge) return;
            void bridge
              .back(viewId)
              .then(setState)
              .catch((cause: unknown) => {
                setError(errorMessage(cause, "Could not go back in this page."));
              });
          }}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronLeft size={15} />
        </button>
        <button
          type="button"
          aria-label="Go forward"
          title="Go forward"
          disabled={!state.canGoForward || state.loading}
          onClick={() => {
            if (!bridge) return;
            void bridge
              .forward(viewId)
              .then(setState)
              .catch((cause: unknown) => {
                setError(errorMessage(cause, "Could not go forward in this page."));
              });
          }}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronRight size={15} />
        </button>
        <button
          type="button"
          aria-label="Reload page"
          title="Reload page"
          disabled={isBlank || state.loading}
          onClick={() => {
            if (!bridge) return;
            void bridge
              .reload(viewId)
              .then(setState)
              .catch((cause: unknown) => {
                setError(errorMessage(cause, "This page could not be reloaded."));
              });
          }}
          className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-40"
        >
          {state.loading ? <AverQelLoader size={13} /> : <RefreshCw size={14} />}
        </button>
        <form onSubmit={navigate} className="flex min-w-0 flex-1 items-center gap-1.5">
          <input
            ref={addressRef}
            aria-label="Browser URL"
            autoCapitalize="none"
            autoComplete="url"
            spellCheck={false}
            value={urlInput}
            onChange={(event) => setUrlInput(event.target.value)}
            placeholder="Search or enter website address"
            className="border-border-subtle bg-surface-0 text-foreground placeholder:text-muted-foreground/70 focus:border-primary/60 focus:ring-primary/30 min-w-0 flex-1 rounded-lg border px-3 py-1.5 text-xs outline-none focus:ring-1"
          />
          <button
            type="submit"
            disabled={!urlInput.trim() || state.loading}
            className="bg-primary text-primary-foreground hover:bg-primary/90 rounded-lg px-3 py-1.5 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-40"
          >
            {state.loading ? <AverQelLoader size={12} /> : "Go"}
          </button>
        </form>
      </div>
      {error ? (
        <p
          role="alert"
          className="border-b border-rose-500/25 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300"
        >
          {error}
        </p>
      ) : null}
      <div className="bg-surface-0 relative min-h-0 flex-1">
        <div ref={hostRef} aria-label="Web page" className="absolute inset-0" />
        {isBlank ? (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 text-center">
            <Globe size={28} className="text-muted-foreground" />
            <span className="text-muted-foreground text-xs">Search or enter a website address</span>
          </div>
        ) : null}
        {state.loading ? (
          <div className="pointer-events-none absolute inset-x-0 top-0 h-0.5 overflow-hidden">
            <div className="bg-primary h-full w-1/3 animate-pulse" />
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** The distance one scroll button moves the page, in pixels. */
export const BROWSER_SCROLL_STEP = 600;

/** The keys the browser tab offers as buttons. */
export const BROWSER_KEY_BUTTONS: Array<{ key: string; label: string }> = [
  { key: "Enter", label: "Enter" },
  { key: "Tab", label: "Tab" },
  { key: "Backspace", label: "Backspace" },
  { key: "Escape", label: "Esc" },
];

/**
 * Map a click on the rendered screenshot to a point in the page viewport.
 *
 * The image is scaled to fit the panel and keeps its aspect ratio, so the
 * document area inside the element is narrower or shorter than the element.
 * The point is measured against that area and then divided by its scale.
 */
export function pagePointFromClick(
  event: ReactMouseEvent<HTMLButtonElement>,
  image: HTMLImageElement | null,
  page: BrowserPageState,
): { x: number; y: number } | null {
  const rect = image?.getBoundingClientRect();
  if (!rect || rect.width <= 0 || rect.height <= 0) return null;
  if (event.detail === 0) {
    return { x: page.viewport_width / 2, y: page.viewport_height / 2 };
  }
  const scale = Math.min(rect.width / page.viewport_width, rect.height / page.viewport_height);
  if (!Number.isFinite(scale) || scale <= 0) return null;
  const left = rect.left + (rect.width - page.viewport_width * scale) / 2;
  const top = rect.top + (rect.height - page.viewport_height * scale) / 2;
  const x = (event.clientX - left) / scale;
  const y = (event.clientY - top) / scale;
  if (x < 0 || y < 0 || x >= page.viewport_width || y >= page.viewport_height) return null;
  return { x, y };
}

export function BrowserEmptyState({ notice }: { notice?: string | null }) {
  return (
    <div className="text-foreground bg-surface-0 flex h-full flex-col items-center justify-center p-6 text-center select-none">
      <div className="border-border-subtle bg-surface-1 mb-3.5 flex h-12 w-12 items-center justify-center rounded-xl border">
        <Globe size={23} className="text-primary" />
      </div>
      <h4 className="text-sm font-semibold tracking-tight">In-App Browser</h4>
      <p className="text-muted-foreground mt-1 max-w-[19rem] text-xs leading-5">
        Enter an HTTP(S) address to start browsing
      </p>
      {notice && (
        <p
          role="status"
          className="border-primary/20 bg-primary/10 text-foreground mt-2 max-w-[20rem] rounded-lg border px-2.5 py-1 text-[11px]"
        >
          {notice}
        </p>
      )}
    </div>
  );
}

/**
 * The panel's view of the deployment's browser.
 *
 * The buttons drive the browser's own history, so going back returns to the
 * page the browser recorded and not to the address the user typed last.
 */
export function RuntimeBrowser({ conversationId, initialPage }: RuntimeBrowserProps) {
  const [urlInput, setUrlInput] = useState("");
  const [allowExternal, setAllowExternal] = useState(true);
  const [page, setPage] = useState<BrowserPageState | null>(initialPage);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [textInput, setTextInput] = useState("");
  const screenshotRef = useRef<HTMLImageElement | null>(null);
  const appOrigin = typeof window === "undefined" ? "" : window.location.origin;

  const drive = async (action: () => Promise<BrowserPageState>, failure: string) => {
    setBusy(true);
    try {
      let result: BrowserPageState;
      try {
        result = await action();
      } catch (cause) {
        if (!isMissingSession(cause)) throw cause;
        // The idle sweep closed the session, so a new one is opened and the
        // command is sent again.
        await openBrowserSession(conversationId);
        result = await action();
      }
      setPage(result);
      setError(null);
    } catch (cause) {
      setError(errorMessage(cause, failure));
    } finally {
      setBusy(false);
    }
  };

  const open = () => {
    const raw = urlInput.trim();
    if (!raw) {
      setError("Enter a URL to open.");
      return;
    }
    let normalized = raw;
    const hasScheme =
      /^(https?|javascript|about|data|file|blob|mailto):/i.test(normalized) ||
      /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(normalized);
    if (!hasScheme) {
      if (
        normalized.startsWith("localhost") ||
        normalized.startsWith("127.0.0.1") ||
        normalized.startsWith("0.0.0.0") ||
        normalized.includes(":")
      ) {
        normalized = `http://${normalized}`;
      } else {
        normalized = `https://${normalized}`;
      }
    }
    let parsed: URL;
    try {
      parsed = new URL(normalized);
    } catch {
      setError("Enter a valid HTTP(S) website address, such as https://example.com.");
      return;
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      setError("Only http:// and https:// URLs can be opened.");
      return;
    }
    if (!allowExternal && !isDefaultAllowedHost(parsed, appOrigin)) {
      setError(`${parsed.host} is outside this app. Allow external sites to open it.`);
      return;
    }
    setError(null);
    void drive(
      () => navigateBrowser(conversationId, parsed.toString()),
      "That page could not be opened.",
    );
  };

  const clickPage = (event: ReactMouseEvent<HTMLButtonElement>) => {
    if (!page || busy) return;
    const point = pagePointFromClick(event, screenshotRef.current, page);
    if (!point) return;
    void drive(
      () => clickBrowser(conversationId, point.x, point.y),
      "The click could not be sent to the page.",
    );
  };

  const typeText = () => {
    if (!textInput) {
      setError("Enter text to type into the page.");
      return;
    }
    setError(null);
    void drive(
      () => typeIntoBrowser(conversationId, textInput),
      "The text could not be typed into the page.",
    );
  };

  const loadedUrl = page?.url ?? null;
  const screenshot = page?.screenshot_base64 ?? "";
  const isBlank = !loadedUrl || loadedUrl === "about:blank";

  return (
    <div className="bg-surface-0 text-foreground flex h-full min-h-0 flex-col">
      {/* Top Address & Navigation Bar */}
      <div className="border-border-subtle bg-surface-1 space-y-2 border-b p-2">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            open();
          }}
          className="flex items-center gap-1.5"
        >
          <div className="flex items-center gap-0.5">
            <button
              type="button"
              aria-label="Go back"
              title="Go back"
              disabled={!page?.can_go_back || busy}
              onClick={() =>
                void drive(
                  () => goBrowserBack(conversationId),
                  "The browser could not go back to the earlier page.",
                )
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ChevronLeft size={14} />
            </button>
            <button
              type="button"
              aria-label="Go forward"
              title="Go forward"
              disabled={!page?.can_go_forward || busy}
              onClick={() =>
                void drive(
                  () => goBrowserForward(conversationId),
                  "The browser could not go forward to the later page.",
                )
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ChevronRight size={14} />
            </button>
            <button
              type="button"
              aria-label="Reload the page"
              title="Reload the page"
              disabled={!loadedUrl || isBlank || busy}
              onClick={() =>
                void drive(
                  () => reloadBrowser(conversationId),
                  "The page could not be loaded again.",
                )
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              {busy ? (
                <AverQelLoader size={13} className="text-emerald-400" />
              ) : (
                <RefreshCw size={13} />
              )}
            </button>
          </div>

          <div className="relative min-w-0 flex-1">
            <input
              aria-label="Browser URL"
              value={urlInput}
              onChange={(event) => setUrlInput(event.target.value)}
              placeholder="Enter an HTTP(S) address"
              className="border-border-subtle bg-surface-0 text-foreground placeholder:text-muted-foreground/70 focus:border-primary/60 focus:ring-primary/30 w-full rounded-lg border px-3 py-1.5 text-xs transition outline-none focus:ring-1"
            />
          </div>

          <button
            type="submit"
            disabled={busy || !urlInput.trim()}
            className="bg-primary text-primary-foreground hover:bg-primary/90 rounded-lg px-3 py-1.5 text-xs font-semibold transition active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? <AverQelLoader size={12} className="animate-spin" /> : "Go"}
          </button>
        </form>

        <div className="flex items-center justify-between px-1 text-[11px]">
          <label className="text-foreground/80 hover:text-foreground flex cursor-pointer items-center gap-1.5 select-none">
            <input
              type="checkbox"
              checked={allowExternal}
              onChange={(event) => setAllowExternal(event.target.checked)}
              className="sr-only"
            />
            <span
              className={`flex h-3.5 w-3.5 items-center justify-center rounded border transition ${
                allowExternal
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border-strong bg-surface-0"
              }`}
            >
              {allowExternal && <Check size={10} strokeWidth={3} />}
            </span>
            <span>Allow external sites</span>
          </label>
        </div>
      </div>

      {/* Devtools / Interaction Toolbar */}
      <div className="border-border-subtle bg-surface-1 space-y-1.5 border-b px-2.5 py-1.5">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            typeText();
          }}
          className="flex items-center gap-1.5"
        >
          <input
            aria-label="Text to type into the page"
            value={textInput}
            onChange={(event) => setTextInput(event.target.value)}
            placeholder="Type into the page"
            disabled={busy || isBlank}
            className="border-border-subtle bg-surface-0 text-foreground placeholder:text-muted-foreground/70 focus:border-primary/60 min-w-0 flex-1 rounded-lg border px-2.5 py-1 text-[11px] transition outline-none disabled:opacity-40"
          />
          <button
            type="submit"
            disabled={busy || !textInput || isBlank}
            className="border-border-subtle bg-surface-2 text-foreground hover:border-primary/50 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Type
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-1">
          <span className="text-muted-foreground mr-0.5 text-[10px] font-medium">Keys</span>
          {BROWSER_KEY_BUTTONS.map((entry) => (
            <button
              key={entry.key}
              type="button"
              aria-label={`Press ${entry.label}`}
              title={`Press ${entry.label}`}
              disabled={busy || isBlank}
              onClick={() =>
                void drive(
                  () => pressBrowserKey(conversationId, entry.key),
                  `The ${entry.label} key could not be sent to the page.`,
                )
              }
              className="border-border-subtle bg-surface-0 text-muted-foreground hover:text-foreground hover:bg-surface-2 rounded border px-1.5 py-0.5 font-mono text-[10px] transition active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {entry.label}
            </button>
          ))}
          <div className="ml-auto flex items-center gap-0.5">
            <button
              type="button"
              aria-label="Scroll up"
              title="Scroll up"
              disabled={busy || isBlank}
              onClick={() =>
                void drive(
                  () => scrollBrowser(conversationId, 0, -BROWSER_SCROLL_STEP),
                  "The page could not be scrolled up.",
                )
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ArrowUp size={12} />
            </button>
            <button
              type="button"
              aria-label="Scroll down"
              title="Scroll down"
              disabled={busy || isBlank}
              onClick={() =>
                void drive(
                  () => scrollBrowser(conversationId, 0, BROWSER_SCROLL_STEP),
                  "The page could not be scrolled down.",
                )
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded p-1 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ArrowDown size={12} />
            </button>
          </div>
        </div>
      </div>

      {error ? (
        <p
          role="alert"
          className="mx-3 my-2 rounded-lg border border-rose-500/25 bg-rose-500/10 px-2.5 py-1.5 text-xs leading-4 text-rose-700 dark:text-rose-300"
        >
          {error}
        </p>
      ) : null}

      {/* Address Sub-bar */}
      <div className="border-border-subtle bg-surface-1 text-muted-foreground flex items-center gap-2 border-b px-3 py-1.5 text-[10px]">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
              !isBlank ? "bg-primary" : "bg-muted-foreground/40"
            }`}
          />
          <span
            className="text-muted-foreground truncate font-mono"
            title={loadedUrl ?? "about:blank"}
          >
            {loadedUrl && loadedUrl !== "about:blank" ? loadedUrl : "about:blank"}
          </span>
        </div>
        {loadedUrl && loadedUrl !== "about:blank" ? (
          <a
            href={loadedUrl}
            target="_blank"
            rel="noreferrer noopener"
            className="text-primary hover:text-primary/80 flex shrink-0 items-center gap-1 font-medium transition"
          >
            <span>Open in new tab</span>
            <ExternalLink size={10} />
          </a>
        ) : null}
      </div>

      {/* Main Content Area */}
      <div className="bg-surface-0 min-h-0 flex-1 overflow-hidden">
        {!isBlank && screenshot ? (
          <button
            type="button"
            aria-label="Page preview"
            disabled={busy}
            onClick={clickPage}
            className="bg-surface-0 relative block h-full w-full cursor-default overflow-y-auto border-0 p-0 disabled:cursor-wait"
          >
            <img
              ref={screenshotRef}
              src={`data:image/png;base64,${screenshot}`}
              alt={page?.title ? `The page ${page.title}` : "The page the browser is showing"}
              draggable={false}
              className="pointer-events-none mx-auto block h-auto w-full max-w-none object-contain object-top"
            />
            {busy && (
              <div className="absolute inset-0 flex items-center justify-center bg-black/40 backdrop-blur-[1px]">
                <AverQelLoader size={24} className="animate-spin text-emerald-400" />
              </div>
            )}
          </button>
        ) : (
          <BrowserEmptyState />
        )}
      </div>
    </div>
  );
}

export interface EmbeddedBrowserProps {
  /** Why the deployment has no browser runtime, when it has none. */
  notice: string | null;
}

/**
 * The embedded page view.
 *
 * Only http and https URLs are framed, and the frame runs without
 * `allow-same-origin` so the framed page cannot reach this app's origin.
 * The panel keeps the pages it visited, so the user can go back, go
 * forward, and reload the page that is open.
 */
export function EmbeddedBrowser({ notice }: EmbeddedBrowserProps) {
  const [urlInput, setUrlInput] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [historyIndex, setHistoryIndex] = useState(-1);
  const [allowExternal, setAllowExternal] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const appOrigin = typeof window === "undefined" ? "" : window.location.origin;

  const loadedUrl = historyIndex >= 0 ? (history[historyIndex] ?? null) : null;
  const canGoBack = historyIndex > 0;
  const canGoForward = historyIndex >= 0 && historyIndex < history.length - 1;

  const open = () => {
    const raw = urlInput.trim();
    if (!raw) {
      setError("Enter a URL to open.");
      return;
    }
    let normalized = raw;
    const hasScheme =
      /^(https?|javascript|about|data|file|blob|mailto):/i.test(normalized) ||
      /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(normalized);
    if (!hasScheme) {
      if (
        normalized.startsWith("localhost") ||
        normalized.startsWith("127.0.0.1") ||
        normalized.startsWith("0.0.0.0") ||
        normalized.includes(":")
      ) {
        normalized = `http://${normalized}`;
      } else {
        normalized = `https://${normalized}`;
      }
    }
    let parsed: URL;
    try {
      parsed = new URL(normalized);
    } catch {
      setError("Enter a valid HTTP(S) website address, such as https://example.com.");
      return;
    }
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      setError("Only http:// and https:// URLs can be opened.");
      return;
    }
    if (!allowExternal && !isDefaultAllowedHost(parsed, appOrigin)) {
      setError(`${parsed.host} is outside this app. Allow external sites to open it.`);
      return;
    }
    setError(null);
    const next = parsed.toString();
    setHistory((current) => [...current.slice(0, historyIndex + 1), next]);
    setHistoryIndex((current) => current + 1);
  };

  return (
    <div className="bg-surface-0 text-foreground flex h-full min-h-0 flex-col">
      {/* Top Address & Navigation Bar */}
      <div className="border-border-subtle bg-surface-1 space-y-2 border-b p-2">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            open();
          }}
          className="flex items-center gap-1.5"
        >
          <div className="flex items-center gap-0.5">
            <button
              type="button"
              aria-label="Go back"
              title="Go back"
              disabled={!canGoBack}
              onClick={() => setHistoryIndex((current) => Math.max(0, current - 1))}
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ChevronLeft size={14} />
            </button>
            <button
              type="button"
              aria-label="Go forward"
              title="Go forward"
              disabled={!canGoForward}
              onClick={() =>
                setHistoryIndex((current) => Math.min(history.length - 1, current + 1))
              }
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <ChevronRight size={14} />
            </button>
            <button
              type="button"
              aria-label="Reload the page"
              title="Reload the page"
              disabled={!loadedUrl}
              onClick={() => setReloadToken((current) => current + 1)}
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition disabled:cursor-not-allowed disabled:opacity-30"
            >
              <RefreshCw size={13} />
            </button>
          </div>

          <div className="relative min-w-0 flex-1">
            <input
              aria-label="Browser URL"
              value={urlInput}
              onChange={(event) => {
                setUrlInput(event.target.value);
                setAllowExternal(false);
              }}
              placeholder="Enter an HTTP(S) address"
              className="border-border-subtle bg-surface-0 text-foreground placeholder:text-muted-foreground/70 focus:border-primary/60 focus:ring-primary/30 w-full rounded-lg border px-3 py-1.5 text-xs transition outline-none focus:ring-1"
            />
          </div>

          <button
            type="submit"
            disabled={!urlInput.trim()}
            className="bg-primary text-primary-foreground hover:bg-primary/90 rounded-lg px-3 py-1.5 text-xs font-semibold transition active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Go
          </button>
        </form>

        <div className="flex items-center justify-between px-1 text-[11px]">
          <label className="text-foreground/80 hover:text-foreground flex cursor-pointer items-center gap-1.5 select-none">
            <input
              type="checkbox"
              checked={allowExternal}
              onChange={(event) => setAllowExternal(event.target.checked)}
              className="sr-only"
            />
            <span
              className={`flex h-3.5 w-3.5 items-center justify-center rounded border transition ${
                allowExternal
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border-strong bg-surface-0"
              }`}
            >
              {allowExternal && <Check size={10} strokeWidth={3} />}
            </span>
            <span>Allow external sites</span>
          </label>
        </div>
      </div>

      {error ? (
        <p
          role="alert"
          className="mx-3 my-2 rounded-lg border border-rose-400/20 bg-rose-500/10 px-2.5 py-1.5 text-xs leading-4 text-rose-300"
        >
          {error}
        </p>
      ) : null}

      {/* Address Sub-bar */}
      <div className="border-border-subtle bg-surface-1 text-muted-foreground flex items-center gap-2 border-b px-3 py-1.5 text-[10px]">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
              loadedUrl ? "bg-primary" : "bg-muted-foreground/40"
            }`}
          />
          <span className="truncate font-mono" title={loadedUrl ?? "No page loaded"}>
            {loadedUrl ?? "No page loaded"}
          </span>
        </div>
        {loadedUrl ? (
          <a
            href={loadedUrl}
            target="_blank"
            rel="noreferrer noopener"
            className="text-primary hover:text-primary/80 flex shrink-0 items-center gap-1 font-medium transition"
          >
            <span>Open in new tab</span>
            <ExternalLink size={10} />
          </a>
        ) : null}
      </div>

      {/* Main Content Area */}
      <div className="bg-surface-0 min-h-0 flex-1 overflow-hidden">
        {loadedUrl ? (
          <iframe
            key={`${loadedUrl}#${reloadToken}`}
            title="Browser preview"
            aria-label="Browser preview"
            src={loadedUrl}
            sandbox="allow-scripts allow-forms"
            className="h-full w-full border-0 bg-white"
          />
        ) : (
          <BrowserEmptyState notice={notice} />
        )}
      </div>
    </div>
  );
}
