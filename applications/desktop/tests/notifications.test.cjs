const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");

const {
  createNotificationsController,
  registerNotificationsIpcHandlers,
} = require("../electron/notifications.cjs");

test("notifications controller shows OS notification, replaces same tag, and focuses window on click", async () => {
  const created = [];
  class FakeNotification extends EventEmitter {
    static isSupported() {
      return true;
    }
    constructor(opts) {
      super();
      this.opts = opts;
      this.closed = false;
      this.shown = false;
      created.push(this);
    }
    show() {
      this.shown = true;
    }
    close() {
      this.closed = true;
    }
  }

  let windowShown = false;
  let windowFocused = false;
  const senderEvents = [];
  const fakeWindow = {
    isDestroyed: () => false,
    isMinimized: () => false,
    isFocused: () => false,
  };

  const controller = createNotificationsController({
    electron: { Notification: FakeNotification, app: {} },
    getWindow: () => fakeWindow,
    showWindow: () => {
      windowShown = true;
    },
    focusWindow: () => {
      windowFocused = true;
    },
  });

  const sender = {
    isDestroyed: () => false,
    send: (ch, payload) => senderEvents.push({ ch, payload }),
  };

  const handlers = new Map();
  registerNotificationsIpcHandlers({
    ipcMain: { handle: (ch, fn) => handlers.set(ch, fn) },
    isAverQelSender: (e) => e.trusted === true,
    controller,
  });

  assert.throws(() => handlers.get("notifications:show")({ trusted: false }, {}), /Unauthorized/);

  const res1 = handlers.get("notifications:show")(
    { trusted: true, sender },
    {
      title: "DeepSpace run finished",
      body: "Completed task",
      tag: "run-1",
      route: "/dashboard/deepspace?chatId=c1",
      conversationId: "c1",
    },
  );
  assert.equal(res1.shown, true);
  assert.equal(created[0].shown, true);
  assert.equal(controller.activeCount(), 1);

  // Replacing same tag closes previous notification
  handlers.get("notifications:show")(
    { trusted: true, sender },
    {
      title: "DeepSpace approval needed",
      tag: "run-1",
      route: "/dashboard/deepspace?chatId=c1",
      conversationId: "c1",
    },
  );
  assert.equal(created[0].closed, true);
  assert.equal(controller.activeCount(), 1);

  // Clicking focuses window and notifies renderer
  created[1].emit("click");
  assert.equal(windowShown, true);
  assert.equal(windowFocused, true);
  assert.equal(senderEvents.length, 1);
  assert.equal(senderEvents[0].ch, "notifications:activated");
  assert.equal(senderEvents[0].payload.conversationId, "c1");
  assert.equal(handlers.get("notifications:is-window-focused")({ trusted: true }), false);
});
