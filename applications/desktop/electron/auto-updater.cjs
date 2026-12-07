/**
 * Electron Auto-Updater lifecycle for AverQel Kinesis.
 *
 * Uses electron-updater with manual user confirmation for downloads and
 * automatic installation on app quit. Gracefully no-ops in unpacked/dev runs
 * or when electron-updater is unavailable.
 */

function createAutoUpdaterController(deps = {}) {
  const app = deps.app;
  const dialog = deps.dialog;
  const logger = deps.logger || console;

  let autoUpdater = deps.autoUpdater || null;
  if (!autoUpdater) {
    try {
      ({ autoUpdater } = require("electron-updater"));
    } catch {
      autoUpdater = null;
    }
  }

  const state = {
    supported: Boolean(autoUpdater),
    status: autoUpdater ? "idle" : "unavailable",
    availableVersion: null,
    downloadedVersion: null,
    lastError: null,
  };

  let initialized = false;

  function setupAutoUpdater() {
    if (initialized) return state;
    initialized = true;
    if (!autoUpdater) {
      state.status = "unavailable";
      return state;
    }

    autoUpdater.autoDownload = false;
    autoUpdater.autoInstallOnAppQuit = true;

    autoUpdater.on("checking-for-update", () => {
      state.status = "checking";
      state.lastError = null;
      logger.log?.("[AutoUpdater] Checking for updates...");
    });

    autoUpdater.on("update-available", (info = {}) => {
      const version = String(info.version || "new");
      state.status = "available";
      state.availableVersion = version;
      logger.log?.(`[AutoUpdater] Update available: ${version}`);

      if (!dialog?.showMessageBox) return;
      void dialog
        .showMessageBox({
          type: "info",
          title: "Update Available",
          message: "A new version of AverQel Kinesis is available!",
          detail: `Version ${version} is ready to download. Would you like to update now?`,
          buttons: ["Download & Restart", "Later"],
          defaultId: 0,
          cancelId: 1,
        })
        .then(({ response }) => {
          if (response === 0) {
            state.status = "downloading";
            void autoUpdater.downloadUpdate();
          }
        })
        .catch(() => undefined);
    });

    autoUpdater.on("update-not-available", () => {
      state.status = "up-to-date";
      logger.log?.("[AutoUpdater] No updates available");
    });

    autoUpdater.on("download-progress", (progress = {}) => {
      state.status = "downloading";
      if (typeof progress.percent === "number") {
        logger.log?.(`[AutoUpdater] Download progress: ${progress.percent.toFixed(1)}%`);
      }
    });

    autoUpdater.on("update-downloaded", (info = {}) => {
      const version = String(info.version || state.availableVersion || "new");
      state.status = "downloaded";
      state.downloadedVersion = version;
      logger.log?.(`[AutoUpdater] Update downloaded: ${version}`);

      if (!dialog?.showMessageBox) return;
      void dialog
        .showMessageBox({
          type: "info",
          title: "Update Ready",
          message: `AverQel Kinesis ${version} has been downloaded.`,
          detail: "Restart now to install the update, or it will install automatically when you quit.",
          buttons: ["Restart Now", "Later"],
          defaultId: 0,
          cancelId: 1,
        })
        .then(({ response }) => {
          if (response === 0) {
            autoUpdater.quitAndInstall();
          }
        })
        .catch(() => undefined);
    });

    autoUpdater.on("error", (err) => {
      state.status = "error";
      state.lastError = err instanceof Error ? err.message : String(err);
      logger.warn?.("[AutoUpdater] Update check failed:", state.lastError);
    });

    if (app?.isPackaged) {
      void checkForUpdates();
    }

    return state;
  }

  async function checkForUpdates() {
    if (!autoUpdater) {
      return { ok: false, status: "unavailable", error: "electron-updater is not installed." };
    }
    try {
      await autoUpdater.checkForUpdates();
      return { ok: true, ...getStatus() };
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      state.status = "error";
      state.lastError = message;
      return { ok: false, status: "error", error: message };
    }
  }

  function getStatus() {
    return { ...state };
  }

  return {
    setupAutoUpdater,
    checkForUpdates,
    getStatus,
  };
}

function registerAutoUpdaterIpcHandlers({ ipcMain, isAverQelSender, controller }) {
  const authorize = (event, action) => {
    if (!isAverQelSender(event)) {
      throw new Error(`Unauthorized updater ${action} request.`);
    }
  };

  ipcMain.handle("updater:status", (event) => {
    authorize(event, "status");
    return controller.getStatus();
  });

  ipcMain.handle("updater:check", async (event) => {
    authorize(event, "check");
    return await controller.checkForUpdates();
  });
}

module.exports = {
  createAutoUpdaterController,
  registerAutoUpdaterIpcHandlers,
};
