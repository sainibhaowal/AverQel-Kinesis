const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");

const {
  createAutoUpdaterController,
  registerAutoUpdaterIpcHandlers,
} = require("../electron/auto-updater.cjs");

test("autoUpdater prompts on update-available, downloads on confirm, and installs on restart", async () => {
  const fakeUpdater = new EventEmitter();
  let downloaded = false;
  let quitAndInstalled = false;
  let checked = false;

  fakeUpdater.checkForUpdates = async () => {
    checked = true;
    fakeUpdater.emit("checking-for-update");
    fakeUpdater.emit("update-available", { version: "0.2.0" });
  };
  fakeUpdater.downloadUpdate = async () => {
    downloaded = true;
    fakeUpdater.emit("download-progress", { percent: 50 });
    fakeUpdater.emit("update-downloaded", { version: "0.2.0" });
  };
  fakeUpdater.quitAndInstall = () => {
    quitAndInstalled = true;
  };

  const dialogs = [];
  const controller = createAutoUpdaterController({
    app: { isPackaged: true },
    autoUpdater: fakeUpdater,
    dialog: {
      showMessageBox: async (opts) => {
        dialogs.push(opts);
        return { response: 0 };
      },
    },
    logger: { log: () => {}, warn: () => {} },
  });

  controller.setupAutoUpdater();
  assert.equal(fakeUpdater.autoDownload, false);
  assert.equal(fakeUpdater.autoInstallOnAppQuit, true);
  assert.equal(checked, true);

  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(dialogs.length, 2);
  assert.equal(dialogs[0].title, "Update Available");
  assert.equal(downloaded, true);
  assert.equal(dialogs[1].title, "Update Ready");
  assert.equal(quitAndInstalled, true);
  assert.equal(controller.getStatus().downloadedVersion, "0.2.0");
});

test("autoUpdater handles missing electron-updater gracefully and enforces IPC trust", async () => {
  const controller = createAutoUpdaterController({
    app: { isPackaged: false },
    autoUpdater: null,
  });

  const handlers = new Map();
  registerAutoUpdaterIpcHandlers({
    ipcMain: { handle: (ch, fn) => handlers.set(ch, fn) },
    isAverQelSender: (e) => e.trusted === true,
    controller,
  });

  assert.throws(() => handlers.get("updater:status")({ trusted: false }), /Unauthorized/);
  const status = handlers.get("updater:status")({ trusted: true });
  assert.equal(status.status, "unavailable");
});
