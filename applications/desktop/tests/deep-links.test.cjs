const test = require("node:test");
const assert = require("node:assert/strict");

const {
  extractDeepLinkUrls,
  resolveDeepLinkRoute,
  registerProtocolClient,
  createDeepLinkController,
  registerDeepLinkIpcHandlers,
} = require("../electron/deep-links.cjs");

test("resolveDeepLinkRoute maps valid averqel:// links and rejects unsafe hosts/paths", () => {
  const ds = resolveDeepLinkRoute("averqel://deepspace?chatId=abc-123&workspace=repo");
  assert.equal(ds.route, "/dashboard/deepspace?chatId=abc-123&workspace=repo");
  assert.equal(ds.params.chatId, "abc-123");

  const sub = resolveDeepLinkRoute("averqel://deepspace/chat-99?tab=diff");
  assert.equal(sub.route, "/dashboard/deepspace/chat-99?tab=diff");

  const auth = resolveDeepLinkRoute("averqel://auth/callback?code=xyz");
  assert.equal(auth.route, "/login?code=xyz");

  assert.equal(resolveDeepLinkRoute("https://example.com/deepspace"), null);
  assert.equal(resolveDeepLinkRoute("averqel://unknown-host/foo"), null);
});

test("extractDeepLinkUrls filters averqel:// arguments and registerProtocolClient registers scheme", () => {
  const urls = extractDeepLinkUrls([
    "/usr/bin/averqel",
    "--flag",
    "averqel://deepspace?chatId=1",
    "https://ignored.local",
  ]);
  assert.deepEqual(urls, ["averqel://deepspace?chatId=1"]);

  let registered = null;
  const ok = registerProtocolClient(
    {
      setAsDefaultProtocolClient: (scheme, execPath, args) => {
        registered = { scheme, execPath, args };
        return true;
      },
    },
    { defaultApp: false, argv: ["averqel"] },
  );
  assert.equal(ok, true);
  assert.equal(registered.scheme, "averqel");
});

test("deepLinkController buffers cold-start links until renderer ready and enforces IPC trust", async () => {
  const sent = [];
  let shown = 0;
  const fakeWin = {
    isDestroyed: () => false,
    webContents: {
      send: (channel, payload) => sent.push({ channel, payload }),
    },
  };

  const controller = createDeepLinkController({
    getWindow: () => fakeWin,
    showWindow: () => {
      shown += 1;
    },
  });

  controller.receive(["averqel://deepspace?chatId=cold-start"]);
  assert.equal(sent.length, 0);
  assert.equal(controller.pendingCount(), 1);

  const handlers = new Map();
  registerDeepLinkIpcHandlers({
    ipcMain: { handle: (ch, fn) => handlers.set(ch, fn) },
    isAverQelSender: (e) => e.trusted === true,
    controller,
  });

  assert.throws(() => handlers.get("deep-links:ready")({ trusted: false }), /Unauthorized/);
  const flushed = await handlers.get("deep-links:ready")({ trusted: true });
  assert.equal(flushed.length, 1);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].channel, "deep-links:navigate");
  assert.equal(sent[0].payload.route, "/dashboard/deepspace?chatId=cold-start");

  controller.receive(["averqel://query?q=hello"]);
  assert.equal(sent.length, 2);
  assert.equal(shown, 1);
});
