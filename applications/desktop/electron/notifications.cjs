/**
 * Native OS toast notifications for AverQel Kinesis.
 *
 * Shows desktop notifications when a long DeepSpace run finishes or requires
 * user approval while the window is minimized or unfocused, and focuses the
 * window + activates the target chat when clicked.
 */

const MAX_POSTED_NOTIFICATIONS = 40;

function createNotificationsController(deps = {}) {
  const electron = deps.electron || require("electron");
  const { Notification } = electron;
  const getWindow = deps.getWindow || (() => null);
  const showWindow = deps.showWindow || (() => {});
  const focusWindow = deps.focusWindow || (() => {});
  const app = deps.app || electron.app;

  const posted = new Map();

  function dismiss(tag) {
    if (typeof tag !== "string" || !tag) return false;
    const existing = posted.get(tag);
    if (!existing) return false;
    try {
      existing.close?.();
    } catch {
      // Ignore close errors on already-dismissed OS notifications
    }
    posted.delete(tag);
    return true;
  }

  function show(sender, input = {}) {
    if (typeof Notification?.isSupported === "function" && !Notification.isSupported()) {
      return { shown: false, reason: "unsupported" };
    }
    const title = typeof input.title === "string" && input.title.trim() ? input.title.trim() : "AverQel Kinesis";
    const body = typeof input.body === "string" ? input.body.trim() : "";
    const tag = typeof input.tag === "string" && input.tag.trim() ? input.tag.trim() : `notif-${Date.now()}`;
    const route = typeof input.route === "string" ? input.route : null;
    const conversationId =
      typeof input.conversationId === "string" ? input.conversationId : null;

    dismiss(tag);

    const notification = new Notification({
      title,
      body,
      silent: Boolean(input.silent),
    });

    notification.on("click", () => {
      if (posted.get(tag) === notification) {
        posted.delete(tag);
      }
      const win = getWindow?.();
      showWindow(win);
      focusWindow(win, app);
      if (sender && !sender.isDestroyed?.()) {
        sender.send("notifications:activated", {
          tag,
          route,
          conversationId,
        });
      }
    });

    notification.on("close", () => {
      if (posted.get(tag) === notification) {
        posted.delete(tag);
      }
    });

    if (posted.size >= MAX_POSTED_NOTIFICATIONS) {
      const oldest = posted.keys().next().value;
      if (oldest) dismiss(oldest);
    }

    posted.set(tag, notification);
    notification.show();
    return { shown: true, tag };
  }

  function isWindowFocused() {
    const win = getWindow?.();
    if (!win || win.isDestroyed?.()) return false;
    if (win.isMinimized?.()) return false;
    return Boolean(win.isFocused?.());
  }

  function activeCount() {
    return posted.size;
  }

  return {
    show,
    dismiss,
    isWindowFocused,
    activeCount,
  };
}

function registerNotificationsIpcHandlers({ ipcMain, isAverQelSender, controller }) {
  const authorize = (event, action) => {
    if (!isAverQelSender(event)) {
      throw new Error(`Unauthorized notifications ${action} request.`);
    }
  };

  ipcMain.handle("notifications:show", (event, input) => {
    authorize(event, "show");
    return controller.show(event.sender, input || {});
  });

  ipcMain.handle("notifications:dismiss", (event, tag) => {
    authorize(event, "dismiss");
    return controller.dismiss(tag);
  });

  ipcMain.handle("notifications:is-window-focused", (event) => {
    authorize(event, "focus-check");
    return controller.isWindowFocused();
  });
}

module.exports = {
  MAX_POSTED_NOTIFICATIONS,
  createNotificationsController,
  registerNotificationsIpcHandlers,
};
