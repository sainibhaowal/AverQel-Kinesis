const test = require("node:test");
const assert = require("node:assert/strict");

const {
  createDesktopToolsController,
  registerDesktopToolsIpcHandlers,
  SCREEN_PERMISSION_ERROR,
  AUTOMATION_PERMISSION_ERROR,
} = require("../electron/desktop-tools.cjs");

function createFakeImage(width, height) {
  return {
    isEmpty: () => false,
    getSize: () => ({ width, height }),
    resize: ({ width: nextWidth }) => {
      const nextHeight = Math.max(1, Math.round((height * nextWidth) / width));
      return createFakeImage(nextWidth, nextHeight);
    },
    toPNG: () => Buffer.from(`png:${width}x${height}`),
    toJPEG: (quality) => Buffer.from(`jpeg:${width}x${height}:q${quality}`),
  };
}

function createFakeElectron(overrides = {}) {
  let clipboardValue = "initial clipboard";
  const openedUrls = [];
  return {
    openedUrls,
    electron: {
      clipboard: {
        readText: () => clipboardValue,
        writeText: (text) => {
          clipboardValue = text;
        },
      },
      screen: {
        getCursorScreenPoint: () => ({ x: 1950, y: 100 }),
        getDisplayNearestPoint: () => ({
          id: 22,
          scaleFactor: 2,
          size: { width: 1280, height: 720 },
        }),
      },
      desktopCapturer: {
        getSources: async ({ types }) => {
          if (types.includes("screen")) {
            return [
              { display_id: "11", thumbnail: createFakeImage(1280, 720) },
              { display_id: "22", thumbnail: createFakeImage(2560, 1440) },
            ];
          }
          return [
            { id: "window:1", name: "Visual Studio Code" },
            { id: "window:2", name: "Mozilla Firefox" },
          ];
        },
      },
      shell: {
        openExternal: async (url) => {
          openedUrls.push(url);
        },
      },
      systemPreferences: {
        getMediaAccessStatus: () => "granted",
        isTrustedAccessibilityClient: () => true,
      },
      ...overrides,
    },
  };
}

test("captureScreenshot picks cursor display, caps model PNG to 1568px, and returns 512px thumbnail", async () => {
  const { electron } = createFakeElectron();
  const controller = createDesktopToolsController({ electron, platform: "linux" });

  const result = await controller.captureScreenshot();
  assert.equal(result.display_id, "22");
  assert.equal(result.source_width, 2560);
  assert.equal(result.source_height, 1440);
  assert.equal(result.width, 1568);
  assert.ok(result.height < 1568);
  assert.equal(
    Buffer.from(result.image_b64, "base64").toString("utf8"),
    `png:1568x${result.height}`,
  );
  assert.equal(
    Buffer.from(result.thumbnail_b64, "base64").toString("utf8"),
    "jpeg:512x288:q70",
  );
});

test("captureScreenshot enforces macOS Screen Recording permission", async () => {
  const { electron } = createFakeElectron({
    systemPreferences: {
      getMediaAccessStatus: (kind) => (kind === "screen" ? "denied" : "granted"),
    },
  });
  const controller = createDesktopToolsController({ electron, platform: "darwin" });

  await assert.rejects(() => controller.captureScreenshot(), (err) => {
    assert.equal(err.message, SCREEN_PERMISSION_ERROR);
    return true;
  });
});

test("readClipboardText and writeClipboardText round-trip text and reject invalid input", () => {
  const { electron } = createFakeElectron();
  const controller = createDesktopToolsController({ electron, platform: "linux" });

  assert.deepEqual(controller.readClipboardText(), { text: "initial clipboard" });
  assert.deepEqual(controller.writeClipboardText("SELECT 1;"), { written_chars: 9 });
  assert.deepEqual(controller.readClipboardText(), { text: "SELECT 1;" });
  assert.throws(() => controller.writeClipboardText(123), /must be a string/);
});

test("openUrl validates http(s) URLs and rejects other schemes", async () => {
  const { electron, openedUrls } = createFakeElectron();
  const controller = createDesktopToolsController({ electron, platform: "linux" });

  const res = await controller.openUrl("https://kinesis.averqel.com/docs");
  assert.equal(res.url, "https://kinesis.averqel.com/docs");
  assert.deepEqual(openedUrls, ["https://kinesis.averqel.com/docs"]);

  await assert.rejects(() => controller.openUrl("file:///etc/passwd"), /Only http\(s\) URLs/);
});

test("openApp launches safely across macOS, Linux, and Windows without shell injection", async () => {
  const calls = [];
  const spawned = [];
  const { electron } = createFakeElectron();

  const mac = createDesktopToolsController({
    electron,
    platform: "darwin",
    execFileAsync: async (bin, args) => {
      calls.push([bin, args]);
      return { stdout: "", stderr: "" };
    },
  });
  await mac.openApp("Visual Studio Code");
  assert.deepEqual(calls[0], ["/usr/bin/open", ["-a", "Visual Studio Code"]]);

  const linux = createDesktopToolsController({
    electron,
    platform: "linux",
    execFileAsync: async (bin, args) => {
      if (bin === "which" && args[0] === "code") {
        return { stdout: "/usr/bin/code\n", stderr: "" };
      }
      throw new Error("not found");
    },
    spawn: (bin, args, opts) => {
      spawned.push({ bin, args, opts });
      return { unref: () => {} };
    },
  });
  const linuxRes = await linux.openApp("code");
  assert.equal(linuxRes.binary, "/usr/bin/code");
  assert.equal(spawned[0].bin, "/usr/bin/code");
  assert.equal(spawned[0].opts.detached, true);

  const win = createDesktopToolsController({
    electron,
    platform: "win32",
    execFileAsync: async () => ({ stdout: "", stderr: "" }),
  });
  await assert.rejects(() => win.openApp("calc.exe & whoami"), /unsupported shell characters/);
});

test("listWindows handles macOS AppleScript, Automation permission denial, and Linux desktopCapturer fallback", async () => {
  const { electron } = createFakeElectron();

  const mac = createDesktopToolsController({
    electron,
    platform: "darwin",
    execFileAsync: async () => ({
      stdout: "Code\tmain.py — Kinesis\nTerminal\tzsh\n",
      stderr: "",
    }),
  });
  assert.deepEqual(await mac.listWindows(), {
    platform: "darwin",
    windows: [
      { app: "Code", title: "main.py — Kinesis" },
      { app: "Terminal", title: "zsh" },
    ],
  });

  const macDenied = createDesktopToolsController({
    electron,
    platform: "darwin",
    execFileAsync: async () => {
      throw new Error("execution error: Not authorized to send Apple events (-1743)");
    },
  });
  await assert.rejects(() => macDenied.listWindows(), (err) => {
    assert.equal(err.message, AUTOMATION_PERMISSION_ERROR);
    return true;
  });

  const linuxFallback = createDesktopToolsController({
    electron,
    platform: "linux",
    execFileAsync: async () => {
      throw new Error("wmctrl missing");
    },
  });
  assert.deepEqual(await linuxFallback.listWindows(), {
    platform: "linux",
    windows: [
      { app: "window:1", title: "Visual Studio Code" },
      { id: undefined, app: "window:2", title: "Mozilla Firefox" }.app
        ? { app: "window:2", title: "Mozilla Firefox" }
        : null,
    ].filter(Boolean),
  });
});

test("dispatchDesktopTool rejects unknown tools, deduplicates request_id, and enforces IPC trust", async () => {
  let reads = 0;
  const { electron } = createFakeElectron({
    clipboard: {
      readText: () => {
        reads += 1;
        return "hello";
      },
      writeText: () => {},
    },
  });
  const controller = createDesktopToolsController({ electron, platform: "linux" });

  const bad = await controller.dispatchDesktopTool({
    request_id: "r1",
    tool: "rm_rf",
    params: {},
  });
  assert.equal(bad.ok, false);
  assert.match(bad.error, /Unsupported desktop tool/);

  const [a, b] = await Promise.all([
    controller.dispatchDesktopTool({ request_id: "dup-1", tool: "read_clipboard" }),
    controller.dispatchDesktopTool({ request_id: "dup-1", tool: "read_clipboard" }),
  ]);
  assert.equal(a.ok, true);
  assert.equal(b.ok, true);
  assert.equal(reads, 1);

  const handlers = new Map();
  registerDesktopToolsIpcHandlers({
    ipcMain: {
      handle: (channel, fn) => handlers.set(channel, fn),
    },
    isAverQelSender: (event) => event.trusted === true,
    controller,
  });

  await assert.rejects(
    () => handlers.get("desktop-tools:dispatch")({ trusted: false }, { tool: "read_clipboard" }),
    /Unauthorized/,
  );
  const okRes = await handlers.get("desktop-tools:dispatch")(
    { trusted: true },
    { request_id: "ipc-1", tool: "read_clipboard" },
  );
  assert.equal(okRes.ok, true);
  assert.deepEqual(okRes.data, { text: "hello" });
});
