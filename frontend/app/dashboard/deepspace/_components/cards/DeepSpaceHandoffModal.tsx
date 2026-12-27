"use client";

import { useState } from "react";
import { ArrowRightLeft, FolderOpen, GitBranch, X } from "lucide-react";

import {
  handoffConversation,
  type HandoffMode,
  type HandoffResponse,
} from "../../_lib/api/handoff-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";

interface DeepSpaceHandoffModalProps {
  conversationId: string;
  workspaces: Workspace[];
  activeWorkspaceId?: string | null;
  defaultSummary: string;
  onClose: () => void;
  onCompleted: (result: HandoffResponse) => void;
}

export default function DeepSpaceHandoffModal({
  conversationId,
  workspaces,
  activeWorkspaceId,
  defaultSummary,
  onClose,
  onCompleted,
}: DeepSpaceHandoffModalProps) {
  const [mode, setMode] = useState<HandoffMode>("worktree");
  const [branchName, setBranchName] = useState("");
  const [baseRef, setBaseRef] = useState("");
  const [targetWorkspaceId, setTargetWorkspaceId] = useState(
    () => workspaces.find((w) => w.id !== activeWorkspaceId)?.id ?? workspaces[0]?.id ?? "",
  );
  const [targetPath, setTargetPath] = useState("");
  const [targetName, setTargetName] = useState("");
  const [summary, setSummary] = useState(defaultSummary);
  const [createNewSession, setCreateNewSession] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await handoffConversation(conversationId, {
        mode,
        branchName: branchName.trim() || undefined,
        baseRef: baseRef.trim() || undefined,
        targetWorkspaceId: mode === "workspace" ? targetWorkspaceId : undefined,
        targetPath: mode === "directory" ? targetPath.trim() : undefined,
        targetName: targetName.trim() || undefined,
        summary: summary.trim() || undefined,
        createNewSession,
      });
      onCompleted(res);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete session handoff.");
    } finally {
      setBusy(false);
    }
  };

  const canSubmit =
    mode === "worktree"
      ? true
      : mode === "workspace"
        ? Boolean(targetWorkspaceId)
        : Boolean(targetPath.trim());

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Hand off or Move Session"
      className="fixed inset-0 z-[130] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="border-glass-border bg-surface-1 flex max-h-[86vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl border shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="border-glass-border flex items-center justify-between border-b px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="bg-primary/15 text-primary flex h-8 w-8 items-center justify-center rounded-xl">
              <ArrowRightLeft size={16} />
            </div>
            <div>
              <h3 className="text-foreground text-sm font-bold">
                Hand Off / Move Session to Workspace
              </h3>
              <p className="text-muted-foreground text-[11px]">
                Move into a new Git worktree branch or another workspace directory with context.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close handoff dialog"
            className="text-muted-foreground hover:text-foreground rounded-lg p-1"
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {/* Destination Mode Selector */}
          <div className="grid grid-cols-3 gap-2">
            <button
              type="button"
              onClick={() => setMode("worktree")}
              className={`flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                mode === "worktree"
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-glass-border bg-background/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              <GitBranch size={13} />
              New Worktree
            </button>
            <button
              type="button"
              onClick={() => setMode("workspace")}
              className={`flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                mode === "workspace"
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-glass-border bg-background/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              <FolderOpen size={13} />
              Workspace
            </button>
            <button
              type="button"
              onClick={() => setMode("directory")}
              className={`flex items-center justify-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                mode === "directory"
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-glass-border bg-background/50 text-muted-foreground hover:text-foreground"
              }`}
            >
              <FolderOpen size={13} />
              New Directory
            </button>
          </div>

          {mode === "worktree" && (
            <div className="space-y-3">
              <div>
                <label className="text-foreground mb-1 block text-xs font-semibold">
                  New branch / worktree name
                </label>
                <input
                  type="text"
                  value={branchName}
                  onChange={(e) => setBranchName(e.target.value)}
                  placeholder="e.g. fix/auth-bug (leave blank for auto-name)"
                  className="border-glass-border bg-background/60 text-foreground focus:border-primary/50 w-full rounded-xl border px-3 py-2 text-xs outline-none"
                />
              </div>
              <div>
                <label className="text-foreground mb-1 block text-xs font-semibold">
                  Base branch / ref (optional)
                </label>
                <input
                  type="text"
                  value={baseRef}
                  onChange={(e) => setBaseRef(e.target.value)}
                  placeholder="e.g. main (defaults to current HEAD)"
                  className="border-glass-border bg-background/60 text-foreground focus:border-primary/50 w-full rounded-xl border px-3 py-2 text-xs outline-none"
                />
              </div>
            </div>
          )}

          {mode === "workspace" && (
            <div>
              <label className="text-foreground mb-1 block text-xs font-semibold">
                Select target workspace
              </label>
              <select
                value={targetWorkspaceId}
                onChange={(e) => setTargetWorkspaceId(e.target.value)}
                aria-label="Target workspace"
                className="border-glass-border bg-background/60 text-foreground w-full rounded-xl border px-3 py-2 text-xs outline-none"
              >
                {workspaces.map((ws) => (
                  <option key={ws.id} value={ws.id}>
                    {ws.name} ({ws.path})
                  </option>
                ))}
              </select>
            </div>
          )}

          {mode === "directory" && (
            <div className="space-y-3">
              <div>
                <label className="text-foreground mb-1 block text-xs font-semibold">
                  Destination directory path
                </label>
                <input
                  type="text"
                  value={targetPath}
                  onChange={(e) => setTargetPath(e.target.value)}
                  placeholder="/path/to/project-folder"
                  className="border-glass-border bg-background/60 text-foreground focus:border-primary/50 w-full rounded-xl border px-3 py-2 font-mono text-xs outline-none"
                />
              </div>
              <div>
                <label className="text-foreground mb-1 block text-xs font-semibold">
                  Workspace label (optional)
                </label>
                <input
                  type="text"
                  value={targetName}
                  onChange={(e) => setTargetName(e.target.value)}
                  placeholder="My Project"
                  className="border-glass-border bg-background/60 text-foreground focus:border-primary/50 w-full rounded-xl border px-3 py-2 text-xs outline-none"
                />
              </div>
            </div>
          )}

          {/* Handoff Context Summary */}
          <div>
            <label className="text-foreground mb-1 block text-xs font-semibold">
              Handoff context summary
            </label>
            <textarea
              rows={4}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Goal, key findings, files inspected, and next steps..."
              className="border-glass-border bg-background/60 text-foreground focus:border-primary/50 w-full rounded-xl border p-3 text-xs leading-relaxed outline-none"
            />
          </div>

          <label className="border-glass-border bg-background/40 flex cursor-pointer items-start gap-2.5 rounded-xl border p-3">
            <input
              type="checkbox"
              checked={createNewSession}
              onChange={(e) => setCreateNewSession(e.target.checked)}
              className="mt-0.5"
            />
            <div>
              <div className="text-foreground text-xs font-semibold">
                Fork into a new handed-off session
              </div>
              <div className="text-muted-foreground text-[11px]">
                Keep the original chat on the old workspace and continue in a fresh linked session.
              </div>
            </div>
          </label>

          {error && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-300">
              {error}
            </div>
          )}
        </div>

        <div className="border-glass-border flex items-center justify-end gap-2 border-t px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="border-glass-border text-muted-foreground hover:text-foreground rounded-xl border px-3.5 py-2 text-xs font-semibold"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={busy || !canSubmit}
            onClick={() => void handleSubmit()}
            className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold disabled:opacity-50"
          >
            <ArrowRightLeft size={13} />
            {busy ? "Handing off…" : "Hand Off & Switch"}
          </button>
        </div>
      </div>
    </div>
  );
}
