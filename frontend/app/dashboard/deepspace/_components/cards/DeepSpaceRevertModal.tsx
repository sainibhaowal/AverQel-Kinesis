"use client";

import { useEffect, useState } from "react";
import {
  CheckSquare,
  ChevronDown,
  ChevronRight,
  FileDiff,
  History,
  RotateCcw,
  Square,
  Undo2,
  X,
} from "lucide-react";

import {
  applyMessageRevert,
  previewMessageRevert,
  undoLastRevert,
  type ApplyRevertResponse,
  type RevertPreviewFile,
  type UndoRevertResponse,
} from "../../_lib/api/revert-api";

interface DeepSpaceRevertModalProps {
  conversationId: string;
  messageId: string | null;
  onClose: () => void;
  onReverted: (result: ApplyRevertResponse, rewoundMessages: boolean) => void;
  onUndone: (result: UndoRevertResponse) => void;
}

export default function DeepSpaceRevertModal({
  conversationId,
  messageId,
  onClose,
  onReverted,
  onUndone,
}: DeepSpaceRevertModalProps) {
  const [loading, setLoading] = useState(Boolean(messageId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<RevertPreviewFile[]>([]);
  const [selectedPaths, setSelectedPaths] = useState<Set<string>>(() => new Set());
  const [expandedDiffs, setExpandedDiffs] = useState<Set<string>>(() => new Set());
  const [rewindMessages, setRewindMessages] = useState(false);
  const [hasUndoRevert, setHasUndoRevert] = useState(false);

  useEffect(() => {
    if (!messageId) return;
    let active = true;

    const loadPreview = async () => {
      try {
        const res = await previewMessageRevert(conversationId, messageId);
        if (!active) return;
        setError(null);
        setFiles(res.files);
        setSelectedPaths(new Set(res.files.map((f) => f.path)));
        setExpandedDiffs(new Set());
        setHasUndoRevert(res.has_undo_revert);
      } catch (err) {
        if (!active) return;
        setFiles([]);
        setError(err instanceof Error ? err.message : "Could not load revert preview.");
      } finally {
        if (active) setLoading(false);
      }
    };

    void loadPreview();

    return () => {
      active = false;
    };
  }, [conversationId, messageId]);

  if (!messageId) return null;

  const togglePath = (path: string) => {
    setSelectedPaths((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const toggleDiff = (path: string) => {
    setExpandedDiffs((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const handleApply = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await applyMessageRevert(conversationId, {
        messageId,
        selectedPaths: Array.from(selectedPaths),
        rewindMessages,
      });
      onReverted(result, rewindMessages);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply revert.");
    } finally {
      setBusy(false);
    }
  };

  const handleUndo = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await undoLastRevert(conversationId);
      onUndone(result);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to undo revert.");
    } finally {
      setBusy(false);
    }
  };

  const statusBadge = (status: RevertPreviewFile["status"]) => {
    if (status === "added") {
      return (
        <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-400">
          will remove
        </span>
      );
    }
    if (status === "deleted") {
      return (
        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-bold text-emerald-400">
          will restore
        </span>
      );
    }
    return (
      <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-bold text-sky-400">
        will revert
      </span>
    );
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Time-Machine Revert"
      className="fixed inset-0 z-[130] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="border-glass-border bg-surface-1 flex max-h-[84vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="border-glass-border flex items-center justify-between border-b px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="bg-primary/15 text-primary flex h-8 w-8 items-center justify-center rounded-xl">
              <History size={16} />
            </div>
            <div>
              <h3 className="text-foreground text-sm font-bold">Time-Machine Revert</h3>
              <p className="text-muted-foreground text-[11px]">
                Choose exactly which workspace files to restore and whether to rewind messages.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close revert dialog"
            className="text-muted-foreground hover:text-foreground rounded-lg p-1"
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {loading ? (
            <div className="text-muted-foreground py-10 text-center text-sm">
              Comparing workspace against turn snapshot…
            </div>
          ) : error ? (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-xs text-red-300">
              {error}
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-foreground text-xs font-semibold">
                  {files.length === 0
                    ? "Workspace already matches this turn snapshot."
                    : `${selectedPaths.size} of ${files.length} changed files selected to revert`}
                </div>
                {files.length > 0 && (
                  <div className="flex items-center gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setSelectedPaths(new Set(files.map((f) => f.path)))}
                      className="text-primary hover:underline"
                    >
                      Select all
                    </button>
                    <span className="text-muted-foreground">·</span>
                    <button
                      type="button"
                      onClick={() => setSelectedPaths(new Set())}
                      className="text-muted-foreground hover:text-foreground hover:underline"
                    >
                      Select none
                    </button>
                  </div>
                )}
              </div>

              {files.length > 0 && (
                <div className="space-y-2">
                  {files.map((file) => {
                    const checked = selectedPaths.has(file.path);
                    const expanded = expandedDiffs.has(file.path);
                    return (
                      <div
                        key={file.path}
                        className="border-glass-border bg-background/50 overflow-hidden rounded-xl border"
                      >
                        <div className="flex items-center justify-between gap-2 px-3 py-2.5">
                          <button
                            type="button"
                            onClick={() => togglePath(file.path)}
                            aria-label={`Toggle ${file.path}`}
                            className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                          >
                            {checked ? (
                              <CheckSquare size={15} className="text-primary shrink-0" />
                            ) : (
                              <Square size={15} className="text-muted-foreground shrink-0" />
                            )}
                            <FileDiff size={14} className="text-muted-foreground shrink-0" />
                            <span className="text-foreground truncate font-mono text-xs">
                              {file.path}
                            </span>
                          </button>
                          <div className="flex shrink-0 items-center gap-2">
                            {statusBadge(file.status)}
                            <span className="font-mono text-[10px] text-emerald-400">
                              +{file.additions}
                            </span>
                            <span className="font-mono text-[10px] text-red-400">
                              -{file.deletions}
                            </span>
                            <button
                              type="button"
                              onClick={() => toggleDiff(file.path)}
                              aria-label={`Preview diff for ${file.path}`}
                              className="text-muted-foreground hover:text-foreground rounded p-1"
                            >
                              {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                            </button>
                          </div>
                        </div>
                        {expanded && (
                          <pre className="border-glass-border max-h-60 overflow-auto border-t bg-black/40 p-3 font-mono text-[11px] leading-relaxed text-slate-200">
                            {file.diff || "(No line diff available)"}
                          </pre>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Flexible Transcript Rewind Option */}
              <div className="border-glass-border bg-background/40 rounded-xl border p-3.5">
                <label className="flex cursor-pointer items-start gap-2.5">
                  <input
                    type="checkbox"
                    checked={rewindMessages}
                    onChange={(e) => setRewindMessages(e.target.checked)}
                    className="mt-0.5"
                  />
                  <div>
                    <div className="text-foreground text-xs font-semibold">
                      Also rewind conversation messages after this turn
                    </div>
                    <div className="text-muted-foreground text-[11px]">
                      Unchecked: restores only the selected files and keeps your full chat history.
                      Checked: also removes messages sent after this turn.
                    </div>
                  </div>
                </label>
              </div>
            </>
          )}
        </div>

        <div className="border-glass-border flex flex-wrap items-center justify-between gap-3 border-t px-5 py-3.5">
          <div>
            {hasUndoRevert && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleUndo()}
                className="border-glass-border text-foreground hover:bg-foreground/[0.05] inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold"
              >
                <Undo2 size={13} />
                Undo Last Revert
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="border-glass-border text-muted-foreground hover:text-foreground rounded-xl border px-3.5 py-2 text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy || loading || (selectedPaths.size === 0 && !rewindMessages)}
              onClick={() => void handleApply()}
              className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold disabled:opacity-50"
            >
              <RotateCcw size={13} />
              {busy
                ? "Reverting…"
                : `Revert (${selectedPaths.size} ${selectedPaths.size === 1 ? "file" : "files"})`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
