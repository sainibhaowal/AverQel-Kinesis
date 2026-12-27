export {};

declare global {
  type CodexAccount = {
    id: string;
    email: string | null;
    name: string | null;
    connected: boolean;
    source?: "chatgpt" | "codex_cli";
    planType?: string | null;
  };

  type CodexModel = {
    id: string;
    name: string;
    kind: "chat";
    supportedReasoningEfforts?: string[];
    reasoningEffortValues?: Record<string, string>;
  };

  type ElectronCodexAccount = CodexAccount;
  type ElectronCodexModel = CodexModel;

  type ElectronLocalRuntimeStreamFrame = {
    streamId: string;
    kind: "event" | "error" | "closed";
    event?: Record<string, unknown>;
    message?: string;
    httpStatus?: number;
    code?: string;
  };

  type ElectronBrowserViewState = {
    viewId: string;
    url: string;
    title: string;
    loading: boolean;
    canGoBack: boolean;
    canGoForward: boolean;
    error: string | null;
  };

  interface Window {
    electron?: {
      isElectron: true;
      window: {
        minimize: () => Promise<void>;
        close: () => Promise<void>;
        toggleMaximize: () => Promise<boolean>;
        isMaximized: () => Promise<boolean>;
        isDevToolsEnabled?: () => Promise<boolean>;
        unlockDevTools?: () => Promise<boolean>;
        toggleDevTools?: () => Promise<boolean>;
      };
      openExternal: (url: string) => Promise<boolean>;
      browserView?: {
        show: (
          viewId: string,
          bounds: { x: number; y: number; width: number; height: number },
        ) => Promise<ElectronBrowserViewState>;
        hide: (viewId: string) => Promise<void>;
        close: (viewId: string) => Promise<void>;
        navigate: (viewId: string, url: string) => Promise<ElectronBrowserViewState>;
        back: (viewId: string) => Promise<ElectronBrowserViewState>;
        forward: (viewId: string) => Promise<ElectronBrowserViewState>;
        reload: (viewId: string) => Promise<ElectronBrowserViewState>;
        exportState?: (viewId: string) => Promise<{
          cookies: Array<Record<string, unknown>>;
          origins: Array<{ origin: string; localStorage: Array<{ name: string; value: string }> }>;
          active_url?: string | null;
          text_snapshot?: string | null;
          screenshot_base64?: string | null;
        }>;
        onState: (callback: (state: ElectronBrowserViewState) => void) => () => void;
      };
      contextMenu?: {
        setAskDeepSeekAvailable?: (available: boolean) => void;
        onAskDeepSeek: (callback: (text: string) => void) => () => void;
      };
      fileDrag?: {
        prepare: (input: {
          name: string;
          contentType: string;
          bytes: Uint8Array;
        }) => Promise<{ handle: string; name: string }>;
        start: (handle: string) => Promise<boolean>;
        cancel: (handle: string) => Promise<boolean>;
        release: (handle: string) => Promise<boolean>;
      };
      localRuntime?: {
        status: () => Promise<{ available: boolean; providers: string[]; active_streams: number }>;
        startStream: (input: {
          streamId: string;
          providerType: "lmstudio" | "ollama";
          baseUrl: string;
          operation?: "chat" | "health" | "models" | "embed" | "pull";
          request?: Record<string, unknown>;
        }) => Promise<unknown>;
        cancelStream: (streamId: string) => Promise<boolean>;
        onStreamEvent: (callback: (frame: ElectronLocalRuntimeStreamFrame) => void) => () => void;
      };
      fileAccess?: {
        request: (options: {
          path: string;
          operation: "read" | "write" | "delete" | "list";
          scope?: "workspace" | "home" | "system" | "external";
          source?: string;
          details?: string;
        }) => Promise<{
          success?: boolean;
          decision: "allow" | "deny" | "always_allow" | "always_deny";
          checkboxChecked?: boolean;
          reason?: string;
        }>;
        check: (
          path: string,
          operation: "read" | "write" | "delete" | "list",
        ) => Promise<{
          success: boolean;
          allowed: boolean;
          scope: "workspace" | "home" | "system" | "external" | null;
          path: string;
          operation: string;
          source?: "rule" | "default";
          error?: string;
        }>;
        listPermissions: () => Promise<{
          success: boolean;
          permissions: Array<{
            path: string;
            scope: string;
            operations: string[];
            decision: "always_allow" | "always_deny";
            updatedAt: string;
          }>;
        }>;
        grant: (
          path: string,
          scope: string,
          operations: string[],
          decision: "always_allow" | "always_deny",
        ) => Promise<{ success: boolean; permission?: Record<string, unknown>; error?: string }>;
        revoke: (
          path: string,
          scope: string,
        ) => Promise<{ success: boolean; removed?: boolean; error?: string }>;
      };
      desktopTools?: {
        dispatch: (request: {
          request_id: string;
          tool: string;
          params?: Record<string, unknown>;
        }) => Promise<{
          request_id: string;
          ok: boolean;
          data: Record<string, unknown> | null;
          error: string | null;
        }>;
        permissions: () => Promise<{
          platform: string;
          screen: string;
          accessibility: string;
          microphone: string;
        }>;
      };
      updater?: {
        status: () => Promise<{
          supported: boolean;
          status: string;
          availableVersion: string | null;
          downloadedVersion: string | null;
          lastError: string | null;
        }>;
        checkForUpdates: () => Promise<{
          ok: boolean;
          status: string;
          error?: string;
        }>;
      };
      deepLinks?: {
        ready: () => Promise<unknown[]>;
        onNavigate: (
          callback: (payload: {
            rawUrl: string;
            host: string;
            route: string;
            params: Record<string, string>;
          }) => void,
        ) => () => void;
      };
      notifications?: {
        show: (input: {
          title: string;
          body?: string;
          tag?: string;
          silent?: boolean;
          route?: string | null;
          conversationId?: string | null;
        }) => Promise<{ shown: boolean; tag?: string; reason?: string }>;
        dismiss: (tag: string) => Promise<boolean>;
        isWindowFocused: () => Promise<boolean>;
        onActivated: (
          callback: (payload: {
            tag: string;
            route?: string | null;
            conversationId?: string | null;
          }) => void,
        ) => () => void;
      };
    };
  }
}
