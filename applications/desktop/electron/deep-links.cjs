/**
 * Deep link (`averqel://`) registration, parsing, and delivery for AverQel Kinesis.
 */

const path = require("node:path");

const DEEP_LINK_SCHEME = "averqel";

const ROUTE_MAP = {
  deepspace: "/dashboard/deepspace",
  query: "/dashboard/query",
  documents: "/dashboard/documents",
  connectors: "/dashboard/mcp",
  mcp: "/dashboard/mcp",
  settings: "/dashboard/settings",
  providers: "/dashboard/settings/providers",
  "deepspace-settings": "/dashboard/settings/deepspace",
  auth: "/login",
};

function extractDeepLinkUrls(argv = []) {
  if (!Array.isArray(argv)) return [];
  return argv
    .filter((arg) => typeof arg === "string" && arg.trim().toLowerCase().startsWith(`${DEEP_LINK_SCHEME}://`))
    .map((arg) => arg.trim());
}

function resolveDeepLinkRoute(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) return null;
  let parsed;
  try {
    parsed = new URL(rawUrl.trim());
  } catch {
    return null;
  }
  if (parsed.protocol !== `${DEEP_LINK_SCHEME}:`) return null;

  const host = (parsed.hostname || "").toLowerCase();
  const basePath = ROUTE_MAP[host];
  if (!basePath) {
    return null;
  }

  const cleanSegments = parsed.pathname
    .split("/")
    .map((seg) => seg.trim())
    .filter((seg) => seg && seg !== "." && seg !== "..");

  const fullPath =
    cleanSegments.length > 0 && host !== "auth"
      ? `${basePath}/${cleanSegments.map(encodeURIComponent).join("/")}`
      : basePath;

  const query = parsed.search || "";
  return {
    rawUrl: parsed.toString(),
    host,
    route: `${fullPath}${query}`,
    params: Object.fromEntries(parsed.searchParams.entries()),
  };
}

function registerProtocolClient(app, processObj = process) {
  if (!app?.setAsDefaultProtocolClient) return false;
  try {
    if (processObj.defaultApp && Array.isArray(processObj.argv) && processObj.argv.length >= 2) {
      return app.setAsDefaultProtocolClient(DEEP_LINK_SCHEME, processObj.execPath, [
        path.resolve(processObj.argv[1]),
      ]);
    }
    return app.setAsDefaultProtocolClient(DEEP_LINK_SCHEME);
  } catch {
    return false;
  }
}

function createDeepLinkController({ getWindow, showWindow } = {}) {
  const pending = [];
  let rendererReady = false;

  function deliver(resolved) {
    const win = getWindow?.();
    if (!rendererReady || !win || win.isDestroyed?.()) {
      pending.push(resolved);
      return false;
    }
    showWindow?.();
    win.webContents.send("deep-links:navigate", resolved);
    return true;
  }

  function receive(urls) {
    const list = Array.isArray(urls) ? urls : [urls];
    const accepted = [];
    for (const raw of list) {
      const resolved = resolveDeepLinkRoute(raw);
      if (!resolved) continue;
      accepted.push(resolved);
      deliver(resolved);
    }
    return accepted;
  }

  function markReady() {
    rendererReady = true;
    const win = getWindow?.();
    if (!win || win.isDestroyed?.()) return [];
    const flushed = pending.splice(0, pending.length);
    for (const item of flushed) {
      win.webContents.send("deep-links:navigate", item);
    }
    return flushed;
  }

  function reset() {
    rendererReady = false;
    pending.length = 0;
  }

  return {
    receive,
    markReady,
    reset,
    pendingCount: () => pending.length,
  };
}

function registerDeepLinkIpcHandlers({ ipcMain, isAverQelSender, controller }) {
  ipcMain.handle("deep-links:ready", (event) => {
    if (!isAverQelSender(event)) {
      throw new Error("Unauthorized deep-links ready request.");
    }
    return controller.markReady();
  });
}

module.exports = {
  DEEP_LINK_SCHEME,
  ROUTE_MAP,
  extractDeepLinkUrls,
  resolveDeepLinkRoute,
  registerProtocolClient,
  createDeepLinkController,
  registerDeepLinkIpcHandlers,
};
