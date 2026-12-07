/**
 * Desktop OS tools for DeepSpace (screenshot, clipboard, app/URL launcher,
 * and cross-platform window listing), executed in the Electron main process.
 */

const { execFile: nodeExecFile, spawn: nodeSpawn } = require("node:child_process");
const { promisify } = require("node:util");

const execFileAsyncDefault = promisify(nodeExecFile);

const MODEL_IMAGE_MAX_EDGE = 1568;
const THUMBNAIL_WIDTH = 512;
const THUMBNAIL_JPEG_QUALITY = 70;
const OPEN_APP_TIMEOUT_MS = 10_000;
const LIST_WINDOWS_TIMEOUT_MS = 10_000;
const MAX_CLIPBOARD_WRITE_CHARS = 2_000_000;

const SCREEN_PERMISSION_ERROR = "permission_denied:screen";
const AUTOMATION_PERMISSION_ERROR = "permission_denied:automation";

const ALLOWED_TOOLS = new Set([
  "screenshot",
  "read_clipboard",
  "write_clipboard",
  "open_app",
  "open_url",
  "list_windows",
]);

const LIST_WINDOWS_APPLESCRIPT = `
tell application "System Events"
  set out to ""
  repeat with proc in (application processes whose visible is true)
    set procName to name of proc
    repeat with w in (windows of proc)
      set out to out & procName & tab & (name of w) & linefeed
    end repeat
  end repeat
  return out
end tell`;

function createDesktopToolsController(deps = {}) {
  const electron = deps.electron || require("electron");
  const execFileAsync = deps.execFileAsync || execFileAsyncDefault;
  const spawn = deps.spawn || nodeSpawn;
  const platform = deps.platform || process.platform;
  const {
    clipboard,
    desktopCapturer,
    screen,
    shell,
    systemPreferences,
  } = electron;

  const activeRuns = new Map();

  function getPermissionStatus() {
    if (platform !== "darwin") {
      return {
        platform,
        screen: "supported",
        accessibility: "supported",
        microphone: "supported",
      };
    }
    return {
      platform,
      screen: systemPreferences?.getMediaAccessStatus?.("screen") || "unknown",
      microphone: systemPreferences?.getMediaAccessStatus?.("microphone") || "unknown",
      accessibility: systemPreferences?.isTrustedAccessibilityClient?.(false)
        ? "granted"
        : "denied",
    };
  }

  async function captureScreenshot() {
    if (
      platform === "darwin" &&
      systemPreferences?.getMediaAccessStatus?.("screen") !== "granted"
    ) {
      throw new Error(SCREEN_PERMISSION_ERROR);
    }

    const cursorPoint = screen.getCursorScreenPoint();
    const target = screen.getDisplayNearestPoint(cursorPoint);
    const scaleFactor = Number(target?.scaleFactor) || 1;
    const physicalSize = {
      width: Math.max(1, Math.round((target?.size?.width || 1280) * scaleFactor)),
      height: Math.max(1, Math.round((target?.size?.height || 720) * scaleFactor)),
    };

    const sources = await desktopCapturer.getSources({
      types: ["screen"],
      thumbnailSize: physicalSize,
    });
    const source =
      sources.find((entry) => String(entry.display_id) === String(target?.id)) ||
      sources[0];

    if (!source || !source.thumbnail || source.thumbnail.isEmpty()) {
      throw new Error("Screen capture returned no image");
    }

    const captured = source.thumbnail;
    const { width: sourceWidth, height: sourceHeight } = captured.getSize();
    const maxEdge = Math.max(sourceWidth, sourceHeight, 1);
    const scale = Math.min(1, MODEL_IMAGE_MAX_EDGE / maxEdge);
    const modelImage =
      scale < 1
        ? captured.resize({ width: Math.max(1, Math.round(sourceWidth * scale)) })
        : captured;
    const { width, height } = modelImage.getSize();
    const thumbnail = captured.resize({
      width: Math.min(THUMBNAIL_WIDTH, Math.max(1, sourceWidth)),
    });

    return {
      image_b64: modelImage.toPNG().toString("base64"),
      thumbnail_b64: thumbnail.toJPEG(THUMBNAIL_JPEG_QUALITY).toString("base64"),
      width,
      height,
      source_width: sourceWidth,
      source_height: sourceHeight,
      display_id: String(target?.id ?? source.display_id ?? "0"),
    };
  }

  function readClipboardText() {
    const text = clipboard.readText();
    return { text: typeof text === "string" ? text : "" };
  }

  function writeClipboardText(text) {
    if (typeof text !== "string") {
      throw new Error("Parameter 'text' must be a string");
    }
    if (text.length > MAX_CLIPBOARD_WRITE_CHARS) {
      throw new Error(
        `Clipboard text exceeds maximum length of ${MAX_CLIPBOARD_WRITE_CHARS} characters`,
      );
    }
    clipboard.writeText(text);
    return { written_chars: text.length };
  }

  async function openUrl(rawUrl) {
    if (typeof rawUrl !== "string" || !rawUrl.trim()) {
      throw new Error("Parameter 'url' must be a non-empty string");
    }
    let parsed;
    try {
      parsed = new URL(rawUrl.trim());
    } catch {
      throw new Error("Invalid URL");
    }
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
      throw new Error("Only http(s) URLs can be opened");
    }
    await shell.openExternal(parsed.toString());
    return { url: parsed.toString() };
  }

  async function openApp(appName) {
    if (typeof appName !== "string" || !appName.trim()) {
      throw new Error("App name is empty");
    }
    const trimmed = appName.trim();
    if (trimmed.length > 200 || /[\0\r\n]/.test(trimmed)) {
      throw new Error("App name contains invalid characters");
    }

    if (platform === "darwin") {
      await execFileAsync("/usr/bin/open", ["-a", trimmed], {
        timeout: OPEN_APP_TIMEOUT_MS,
      });
      return { app: trimmed, platform };
    }

    if (platform === "linux") {
      if (trimmed.endsWith(".desktop")) {
        await execFileAsync("gtk-launch", [trimmed], {
          timeout: OPEN_APP_TIMEOUT_MS,
        });
        return { app: trimmed, platform };
      }

      const candidateName = trimmed.replace(/\s+/g, "-").toLowerCase();
      let resolvedBinary = null;
      for (const probe of [trimmed, candidateName]) {
        if (probe.includes("/") || probe.includes("\\")) continue;
        try {
          const { stdout } = await execFileAsync("which", [probe], {
            timeout: 2_000,
          });
          const pathMatch = String(stdout || "").trim().split("\n")[0];
          if (pathMatch) {
            resolvedBinary = pathMatch;
            break;
          }
        } catch {
          // Continue probing
        }
      }

      if (resolvedBinary) {
        const child = spawn(resolvedBinary, [], {
          detached: true,
          stdio: "ignore",
        });
        child.unref?.();
        return { app: trimmed, binary: resolvedBinary, platform };
      }

      try {
        await execFileAsync("gtk-launch", [candidateName], {
          timeout: OPEN_APP_TIMEOUT_MS,
        });
        return { app: trimmed, desktop_id: candidateName, platform };
      } catch {
        throw new Error(`Could not find or launch Linux application '${trimmed}'`);
      }
    }

    if (platform === "win32") {
      if (/[&|<>^%!"`;$]/.test(trimmed)) {
        throw new Error("App name contains unsupported shell characters");
      }
      await execFileAsync(
        "powershell.exe",
        [
          "-NoProfile",
          "-NonInteractive",
          "-Command",
          `Start-Process -FilePath '${trimmed.replace(/'/g, "''")}'`,
        ],
        { timeout: OPEN_APP_TIMEOUT_MS, windowsHide: true },
      );
      return { app: trimmed, platform };
    }

    throw new Error(`Opening apps is not supported on platform '${platform}'`);
  }

  async function listWindows() {
    if (platform === "darwin") {
      try {
        const { stdout } = await execFileAsync(
          "/usr/bin/osascript",
          ["-e", LIST_WINDOWS_APPLESCRIPT],
          { timeout: LIST_WINDOWS_TIMEOUT_MS },
        );
        const windows = [];
        for (const line of String(stdout || "").split("\n")) {
          const [appName, ...titleParts] = line.split("\t");
          if (!appName || !appName.trim()) continue;
          windows.push({
            app: appName.trim(),
            title: titleParts.join("\t").trim(),
          });
        }
        return { windows, platform };
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        if (message.includes("-1743") || message.toLowerCase().includes("not authorized")) {
          throw new Error(AUTOMATION_PERMISSION_ERROR);
        }
        throw err;
      }
    }

    if (platform === "linux") {
      try {
        const { stdout } = await execFileAsync("wmctrl", ["-l"], {
          timeout: 3_000,
        });
        const windows = [];
        for (const line of String(stdout || "").split("\n")) {
          const match = line.match(/^0x[0-9a-fA-F]+\s+-?\d+\s+\S+\s+(.*)$/);
          if (!match) continue;
          const title = match[1].trim();
          if (title) {
            windows.push({ app: "window", title });
          }
        }
        if (windows.length > 0) {
          return { windows, platform };
        }
      } catch {
        // Fall through to Electron desktopCapturer window enumeration
      }
    }

    const sources = await desktopCapturer.getSources({
      types: ["window"],
      thumbnailSize: { width: 1, height: 1 },
    });
    const windows = sources
      .filter((entry) => typeof entry.name === "string" && entry.name.trim())
      .map((entry) => ({
        app: entry.id || "window",
        title: entry.name.trim(),
      }));
    return { windows, platform };
  }

  async function executeAction(request) {
    const tool = request?.tool;
    if (typeof tool !== "string" || !ALLOWED_TOOLS.has(tool)) {
      throw new Error(`Unsupported desktop tool: ${String(tool)}`);
    }
    const params =
      request?.params && typeof request.params === "object" && !Array.isArray(request.params)
        ? request.params
        : {};

    switch (tool) {
      case "screenshot":
        return await captureScreenshot();
      case "read_clipboard":
        return readClipboardText();
      case "write_clipboard":
        return writeClipboardText(params.text);
      case "open_app":
        return await openApp(params.app);
      case "open_url":
        return await openUrl(params.url);
      case "list_windows":
        return await listWindows();
      default:
        throw new Error(`Unsupported desktop tool: ${tool}`);
    }
  }

  async function runDesktopTool(request, requestId) {
    try {
      const data = await executeAction(request);
      return { request_id: requestId, ok: true, data, error: null };
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      return { request_id: requestId, ok: false, data: null, error: message };
    }
  }

  function dispatchDesktopTool(request) {
    const requestId =
      typeof request?.request_id === "string" ? request.request_id : "";
    if (requestId && activeRuns.has(requestId)) {
      return activeRuns.get(requestId);
    }
    const run = runDesktopTool(request, requestId);
    if (requestId) {
      activeRuns.set(requestId, run);
      void run.finally(() => activeRuns.delete(requestId));
    }
    return run;
  }

  return {
    ALLOWED_TOOLS,
    SCREEN_PERMISSION_ERROR,
    AUTOMATION_PERMISSION_ERROR,
    getPermissionStatus,
    captureScreenshot,
    readClipboardText,
    writeClipboardText,
    openApp,
    openUrl,
    listWindows,
    dispatchDesktopTool,
  };
}

function registerDesktopToolsIpcHandlers({ ipcMain, isAverQelSender, controller }) {
  const tools = controller || createDesktopToolsController();
  const authorize = (event, action) => {
    if (!isAverQelSender(event)) {
      throw new Error(`Unauthorized desktop tools ${action} request.`);
    }
  };

  ipcMain.handle("desktop-tools:dispatch", async (event, request) => {
    authorize(event, "dispatch");
    if (!request || typeof request !== "object" || Array.isArray(request)) {
      return { request_id: "", ok: false, data: null, error: "Invalid desktop tool request." };
    }
    return await tools.dispatchDesktopTool(request);
  });

  ipcMain.handle("desktop-tools:permissions", (event) => {
    authorize(event, "permissions");
    return tools.getPermissionStatus();
  });

  return tools;
}

module.exports = {
  ALLOWED_TOOLS,
  SCREEN_PERMISSION_ERROR,
  AUTOMATION_PERMISSION_ERROR,
  createDesktopToolsController,
  registerDesktopToolsIpcHandlers,
};
