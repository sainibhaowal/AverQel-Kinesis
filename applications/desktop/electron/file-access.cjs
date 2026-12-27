"use strict";

const { BrowserWindow, dialog } = require("electron");
const path = require("node:path");

const FILE_ACCESS_SCOPES = {
  WORKSPACE: "workspace",
  HOME: "home",
  SYSTEM: "system",
  EXTERNAL: "external",
};

const FILE_OPERATIONS = ["read", "write", "delete", "list"];

/**
 * Determine the scope of a file path relative to the workspace and home directories.
 */
function getFileScope(filePath, workspaceRoot, homeDir) {
  const resolvedPath = path.resolve(filePath);
  const workspacePath = path.resolve(workspaceRoot);

  // Check if it's inside the workspace
  if (resolvedPath.startsWith(workspacePath + path.sep) || resolvedPath === workspacePath) {
    return FILE_ACCESS_SCOPES.WORKSPACE;
  }

  // Check if it's in the user's home directory
  if (homeDir && resolvedPath.startsWith(homeDir + path.sep)) {
    return FILE_ACCESS_SCOPES.HOME;
  }

  // Check if it's a system path
  const systemPaths = [
    "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/etc", "/lib", "/lib64",
    "/usr/lib", "/usr/lib64", "/var", "/etc", "/boot", "/sys", "/proc",
    "C:\\Windows", "C:\\Program Files", "C:\\Program Files (x86)",
    "C:\\System32", "C:\\SysWOW64",
  ];

  for (const sysPath of systemPaths) {
    if (resolvedPath.startsWith(path.resolve(sysPath) + path.sep)) {
      return FILE_ACCESS_SCOPES.SYSTEM;
    }
  }

  return FILE_ACCESS_SCOPES.EXTERNAL;
}

/**
 * Check if the file operation is allowed based on scope and operation.
 */
function isOperationAllowed(scope, operation) {
  if (!FILE_OPERATIONS.includes(operation)) return false;

  switch (scope) {
    case FILE_ACCESS_SCOPES.WORKSPACE:
      return true; // Always allow workspace operations
    case FILE_ACCESS_SCOPES.HOME:
      return FILE_OPERATIONS.includes(operation); // Allow all operations in home
    case FILE_ACCESS_SCOPES.SYSTEM:
      return false; // Never allow system operations by default
    case FILE_ACCESS_SCOPES.EXTERNAL:
      return false; // External requires explicit permission
    default:
      return false;
  }
}

/**
 * Show a file access permission dialog to the user.
 */
async function showFileAccessDialog(window, options, dialogImpl = dialog) {
  const {
    path: filePath,
    operation,
    scope,
    source = "backend",
    details = "",
  } = options;

  const scopeLabels = {
    workspace: "Workspace",
    home: "Home Directory",
    system: "System Files",
    external: "External Location",
  };

  const operationLabels = {
    read: "read",
    write: "write to",
    delete: "delete",
    list: "list files in",
  };

  const scopeLabel = scopeLabels[scope] || scope;
  const operationLabel = operationLabels[operation] || operation;

  const message = `The ${source} is requesting permission to ${operationLabel} a file in ${scopeLabel.toLowerCase()}.`;
  const detail = [
    `Path: ${filePath}`,
    `Operation: ${operationLabel}`,
    `Scope: ${scopeLabel}`,
    details ? `Details: ${details}` : "",
  ].filter(Boolean).join("\n");

  const buttons = [
    "Deny",
    "Allow Once",
    "Always Allow",
    "Always Deny",
  ];

  const response = await dialogImpl.showMessageBox(window, {
    type: "question",
    title: "File Access Request",
    message,
    detail,
    buttons,
    defaultId: 1, // "Allow Once" as default
    cancelId: 0, // "Deny" as cancel
    noLink: true,
    icon: undefined, // Could add a custom icon
  });

  const responseMap = {
    0: "deny",
    1: "allow",
    2: "always_allow",
    3: "always_deny",
  };

  return {
    decision: responseMap[response.response] || "deny",
    checkboxChecked: false, // We don't use checkboxes in this dialog
  };
}

/**
 * Register IPC handlers for file access permissions.
 */
function registerFileAccessIpcHandlers({
  ipcMain,
  getWindow,
  getWorkspaceRoot,
  getHomeDir,
  isAverQelSender: isTrustedSender = isAverQelSender,
  dialogImpl = dialog,
  browserWindowImpl = BrowserWindow,
  permissionStore = new Map(),
}) {
  const authorize = (event, action) => {
    if (!isTrustedSender(event)) {
      throw new Error(`Unauthorized file access ${action}.`);
    }
  };

  const makeKey = (rawPath, scope) =>
    `${String(scope || "").trim()}::${path.resolve(String(rawPath || ""))}`;

  const listPermissions = () => Array.from(permissionStore.values());

  ipcMain.handle("file-access:request", async (event, options = {}) => {
    authorize(event, "request");

    const window =
      browserWindowImpl?.fromWebContents?.(event.sender) || getWindow?.() || null;
    if (!window) {
      return { success: false, decision: "deny", reason: "No window available" };
    }

    try {
      const result = await showFileAccessDialog(window, options, dialogImpl);
      return { success: true, ...result };
    } catch (error) {
      console.error("File access dialog error:", error);
      return { success: false, decision: "deny", reason: error.message };
    }
  });

  ipcMain.handle("file-access:check", async (event, payload = {}) => {
    authorize(event, "check");

    const targetPath = typeof payload.path === "string" ? payload.path : "";
    const operation = typeof payload.operation === "string" ? payload.operation : "";
    if (!targetPath || !FILE_OPERATIONS.includes(operation)) {
      return {
        success: false,
        allowed: false,
        scope: null,
        path: targetPath,
        operation,
        error: "Invalid file path or operation.",
      };
    }

    const workspaceRoot = getWorkspaceRoot();
    const homeDir = getHomeDir();
    const scope = getFileScope(targetPath, workspaceRoot, homeDir);
    const stored = permissionStore.get(makeKey(targetPath, scope));
    if (
      stored &&
      Array.isArray(stored.operations) &&
      stored.operations.includes(operation)
    ) {
      if (stored.decision === "always_allow") {
        return { success: true, allowed: true, scope, path: targetPath, operation, source: "rule" };
      }
      if (stored.decision === "always_deny") {
        return { success: true, allowed: false, scope, path: targetPath, operation, source: "rule" };
      }
    }

    const allowed = isOperationAllowed(scope, operation);
    return {
      success: true,
      allowed,
      scope,
      path: targetPath,
      operation,
      source: "default",
    };
  });

  ipcMain.handle("file-access:list-permissions", async (event) => {
    authorize(event, "list request");
    return { success: true, permissions: listPermissions() };
  });

  ipcMain.handle("file-access:grant", async (event, payload = {}) => {
    authorize(event, "permission grant");
    const targetPath = typeof payload.path === "string" ? payload.path.trim() : "";
    if (!targetPath) {
      return { success: false, error: "A file path is required." };
    }
    const workspaceRoot = getWorkspaceRoot();
    const homeDir = getHomeDir();
    const scope =
      typeof payload.scope === "string" && payload.scope.trim()
        ? payload.scope.trim()
        : getFileScope(targetPath, workspaceRoot, homeDir);
    const operations = Array.isArray(payload.operations)
      ? payload.operations.filter((op) => FILE_OPERATIONS.includes(op))
      : [...FILE_OPERATIONS];
    const decision =
      payload.decision === "always_deny" ? "always_deny" : "always_allow";
    const resolvedPath = path.resolve(targetPath);
    const entry = {
      path: resolvedPath,
      scope,
      operations,
      decision,
      updatedAt: new Date().toISOString(),
    };
    permissionStore.set(makeKey(resolvedPath, scope), entry);
    return { success: true, permission: entry };
  });

  ipcMain.handle("file-access:revoke", async (event, payload = {}) => {
    authorize(event, "permission revoke");
    const targetPath = typeof payload.path === "string" ? payload.path.trim() : "";
    if (!targetPath) {
      return { success: false, error: "A file path is required." };
    }
    const workspaceRoot = getWorkspaceRoot();
    const homeDir = getHomeDir();
    const scope =
      typeof payload.scope === "string" && payload.scope.trim()
        ? payload.scope.trim()
        : getFileScope(targetPath, workspaceRoot, homeDir);
    const removed = permissionStore.delete(makeKey(targetPath, scope));
    return { success: true, removed };
  });
}

function isAverQelSender(event) {
  // Simple check - in production this would be more robust
  return event.sender && event.sender.getURL().startsWith("http://127.0.0.1:11030");
}

module.exports = {
  FILE_ACCESS_SCOPES,
  FILE_OPERATIONS,
  getFileScope,
  isOperationAllowed,
  showFileAccessDialog,
  registerFileAccessIpcHandlers,
  isAverQelSender,
};
