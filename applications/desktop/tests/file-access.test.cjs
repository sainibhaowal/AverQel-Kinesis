const assert = require("node:assert/strict");
const path = require("node:path");
const test = require("node:test");

const {
  FILE_ACCESS_SCOPES,
  getFileScope,
  isOperationAllowed,
  registerFileAccessIpcHandlers,
} = require("../electron/file-access.cjs");

function createFakeIpc() {
  const handlers = new Map();
  return {
    handlers,
    handle(channel, fn) {
      handlers.set(channel, fn);
    },
  };
}

test("getFileScope classifies workspace, home, system, and external paths", () => {
  const workspace = path.resolve("/home/alice/.averqel-harness");
  const home = path.resolve("/home/alice");

  assert.equal(getFileScope(path.join(workspace, "db/test.db"), workspace, home), FILE_ACCESS_SCOPES.WORKSPACE);
  assert.equal(getFileScope(path.join(home, "notes.txt"), workspace, home), FILE_ACCESS_SCOPES.HOME);
  assert.equal(getFileScope("/etc/passwd", workspace, home), FILE_ACCESS_SCOPES.SYSTEM);
  assert.equal(getFileScope("/mnt/external/data.bin", workspace, home), FILE_ACCESS_SCOPES.EXTERNAL);
});

test("isOperationAllowed enforces default scope rules", () => {
  assert.equal(isOperationAllowed(FILE_ACCESS_SCOPES.WORKSPACE, "write"), true);
  assert.equal(isOperationAllowed(FILE_ACCESS_SCOPES.HOME, "read"), true);
  assert.equal(isOperationAllowed(FILE_ACCESS_SCOPES.SYSTEM, "read"), false);
  assert.equal(isOperationAllowed(FILE_ACCESS_SCOPES.EXTERNAL, "write"), false);
  assert.equal(isOperationAllowed(FILE_ACCESS_SCOPES.WORKSPACE, "exec"), false);
});

test("file-access IPC enforces sender trust, grant/list/revoke, and dialog handling", async () => {
  const ipcMain = createFakeIpc();
  const fakeWindow = { id: 1 };
  const dialogCalls = [];
  registerFileAccessIpcHandlers({
    ipcMain,
    getWindow: () => fakeWindow,
    getWorkspaceRoot: () => path.resolve("/home/alice/.averqel-harness"),
    getHomeDir: () => path.resolve("/home/alice"),
    isAverQelSender: (event) => Boolean(event?.trusted),
    browserWindowImpl: { fromWebContents: () => fakeWindow },
    dialogImpl: {
      showMessageBox: async (_win, options) => {
        dialogCalls.push(options);
        return { response: 2 };
      },
    },
  });

  await assert.rejects(
    () => ipcMain.handlers.get("file-access:list-permissions")({ trusted: false }),
    /Unauthorized/,
  );

  // External path denied by default
  const initialCheck = await ipcMain.handlers.get("file-access:check")(
    { trusted: true },
    { path: "/mnt/data/report.pdf", operation: "read" },
  );
  assert.equal(initialCheck.success, true);
  assert.equal(initialCheck.allowed, false);
  assert.equal(initialCheck.source, "default");

  // Grant rule and verify list + check honor it
  const granted = await ipcMain.handlers.get("file-access:grant")(
    { trusted: true },
    { path: "/mnt/data/report.pdf", scope: "external", operations: ["read"], decision: "always_allow" },
  );
  assert.equal(granted.success, true);

  const listed = await ipcMain.handlers.get("file-access:list-permissions")({ trusted: true });
  assert.equal(listed.permissions.length, 1);

  const allowedCheck = await ipcMain.handlers.get("file-access:check")(
    { trusted: true },
    { path: "/mnt/data/report.pdf", operation: "read" },
  );
  assert.equal(allowedCheck.allowed, true);
  assert.equal(allowedCheck.source, "rule");

  // Revoke rule and verify check returns to default deny
  const revoked = await ipcMain.handlers.get("file-access:revoke")(
    { trusted: true },
    { path: "/mnt/data/report.pdf", scope: "external" },
  );
  assert.equal(revoked.removed, true);

  const afterRevoke = await ipcMain.handlers.get("file-access:check")(
    { trusted: true },
    { path: "/mnt/data/report.pdf", operation: "read" },
  );
  assert.equal(afterRevoke.allowed, false);
  assert.equal(afterRevoke.source, "default");

  // Dialog request uses injected BrowserWindow and dialog without crashing
  const dialogResult = await ipcMain.handlers.get("file-access:request")(
    { trusted: true, sender: {} },
    { path: "/mnt/data/report.pdf", operation: "read", scope: "external" },
  );
  assert.equal(dialogResult.success, true);
  assert.equal(dialogResult.decision, "always_allow");
  assert.equal(dialogCalls.length, 1);
});
