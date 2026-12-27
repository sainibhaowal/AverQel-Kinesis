"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useEffect, useRef, useState } from "react";
import {
  ArrowRightLeft,
  Check,
  ChevronDown,
  FolderPlus,
  FolderTree,
  GitBranch,
  Trash2,
} from "lucide-react";

import SelectWorkspaceDirectoryModal from "../cards/SelectWorkspaceDirectoryModal";
import { createWorktree, listWorktrees, type Workspace } from "../../_lib/workspace/workspace-api";

export interface DeepSpaceWorkspaceMenuProps {
  /** The workspaces the user holds. */
  workspaces: Workspace[];
  /** The workspace the conversation uses. */
  workspace: Workspace | null;
  /** Called when the user picks another workspace. */
  onWorkspaceChange: (workspace: string) => void;
  /** Called when the user asks for a new workspace. */
  onCreateWorkspace: (name: string, path?: string) => void;
  /** Called when the user asks to delete a workspace. */
  onDeleteWorkspace?: (workspaceId: string) => void;
  /** Called when the user wants to hand off or move the active session. */
  onOpenHandoff?: () => void;
  /** Whether the menu can be opened. */
  disabled?: boolean;
  /** Whether a new workspace is being created. */
  creating?: boolean;
  /** The classes the trigger button uses. */
  triggerClassName?: string;
  onMouseEnter?: (event: React.MouseEvent<HTMLButtonElement>) => void;
  onMouseLeave?: (event: React.MouseEvent<HTMLButtonElement>) => void;
  onFocus?: (event: React.FocusEvent<HTMLButtonElement>) => void;
  onBlur?: (event: React.FocusEvent<HTMLButtonElement>) => void;
  "aria-describedby"?: string;
}

/**
 * The workspace menu.
 *
 * A conversation works in one workspace. The menu lists the workspaces the
 * user holds, marks the one in force, and can add another.
 */
export default function DeepSpaceWorkspaceMenu({
  workspaces,
  workspace,
  onWorkspaceChange,
  onCreateWorkspace,
  onDeleteWorkspace,
  onOpenHandoff,
  disabled = false,
  creating = false,
  triggerClassName,
  onMouseEnter,
  onMouseLeave,
  onFocus,
  onBlur,
  "aria-describedby": ariaDescribedBy,
}: DeepSpaceWorkspaceMenuProps) {
  const [open, setOpen] = useState(false);
  const [adding, setAdding] = useState(false);
  const [creatingWorktree, setCreatingWorktree] = useState(false);
  const [checkingWorktree, setCheckingWorktree] = useState(false);
  const [worktreeAvailable, setWorktreeAvailable] = useState<boolean | null>(null);
  const [worktreeError, setWorktreeError] = useState<string | null>(null);
  const [showDirectoryPicker, setShowDirectoryPicker] = useState(false);
  const [name, setName] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
        setAdding(false);
        setName("");
      }
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        setAdding(false);
        setName("");
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    void listWorktrees(workspace?.id)
      .then((result) => {
        if (!active) return;
        setWorktreeAvailable(result.is_git_repo);
        setWorktreeError(
          result.is_git_repo
            ? null
            : (result.message ??
                "This workspace is not inside a Git repository. Choose a Git-backed workspace or initialize Git in this folder before creating a worktree."),
        );
      })
      .catch((error: unknown) => {
        if (!active) return;
        setWorktreeAvailable(false);
        setWorktreeError(
          error instanceof Error ? error.message : "Could not check this workspace's Git status.",
        );
      })
      .finally(() => {
        if (active) setCheckingWorktree(false);
      });
    return () => {
      active = false;
    };
  }, [open, workspace?.id]);

  const submit = () => {
    const trimmed = name.trim();
    if (!trimmed) return;
    onCreateWorkspace(trimmed);
    setName("");
    setAdding(false);
  };

  return (
    <div ref={containerRef} className="relative flex-shrink-0">
      <button
        type="button"
        aria-label="Workspace"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-describedby={ariaDescribedBy}
        disabled={disabled}
        onMouseEnter={onMouseEnter}
        onMouseLeave={onMouseLeave}
        onFocus={onFocus}
        onBlur={onBlur}
        onClick={() => {
          const opening = !open;
          setOpen(opening);
          setAdding(false);
          setName("");
          setWorktreeError(null);
          if (opening) {
            setCheckingWorktree(true);
            setWorktreeAvailable(null);
          }
        }}
        className={
          triggerClassName ??
          "border-glass-border bg-surface-2 text-foreground/60 hover:text-foreground flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition-all hover:bg-white/5 active:scale-95"
        }
      >
        <FolderTree size={11} />
        <span className="max-w-[10rem] truncate">{workspace?.name ?? "Workspace"}</span>
        <ChevronDown
          size={11}
          className={`transition-transform duration-200 ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open ? (
        <div
          role="menu"
          aria-label="Workspace"
          className="deepspace-workspace-menu-surface border-border bg-card text-card-foreground absolute bottom-full left-0 z-[100] mb-2 max-h-[min(24rem,calc(100dvh-2rem))] w-[min(26rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border p-1 shadow-xl"
        >
          {workspaces.map((entry) => {
            const selected = entry.id === workspace?.id;
            const isDefault = entry.id === "default" || entry.is_default;
            return (
              <div
                key={entry.id}
                className={`group/ws flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 transition-all ${
                  selected ? "bg-primary/10" : "hover:bg-muted/80"
                }`}
              >
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked={selected}
                  onClick={() => {
                    setOpen(false);
                    onWorkspaceChange(entry.id);
                  }}
                  className="flex min-w-0 flex-1 items-center gap-2 text-left"
                >
                  <span className="w-3 shrink-0">
                    {selected ? <Check size={12} className="text-emerald-400" /> : null}
                  </span>
                  <span className="flex min-w-0 flex-col">
                    <span className="text-foreground truncate text-[13px] font-semibold">
                      {entry.name}
                    </span>
                    <span className="text-muted-foreground truncate text-[11px]" title={entry.path}>
                      {entry.path}
                    </span>
                  </span>
                </button>
                {!isDefault && onDeleteWorkspace ? (
                  <button
                    type="button"
                    aria-label={`Remove workspace ${entry.name}`}
                    title={`Unlink ${entry.name} from DeepSpace (does not delete real files)`}
                    onClick={(event) => {
                      event.stopPropagation();
                      onDeleteWorkspace(entry.id);
                    }}
                    className="text-muted-foreground hover:bg-muted ml-1 rounded-md p-1 opacity-75 transition-opacity hover:text-red-600 hover:opacity-100 dark:hover:text-red-300"
                  >
                    <Trash2 size={12} />
                  </button>
                ) : null}
              </div>
            );
          })}

          <div className="border-border mt-1 border-t pt-1">
            {adding ? (
              <div className="p-1">
                <input
                  type="text"
                  aria-label="New workspace name"
                  autoFocus
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      submit();
                    }
                  }}
                  placeholder="Workspace name"
                  className="border-border-subtle bg-surface-1 text-foreground placeholder:text-muted-foreground w-full rounded-md border px-2 py-1.5 text-[11px] outline-none"
                />
                <div className="mt-1.5 flex items-center justify-end gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setAdding(false);
                      setName("");
                    }}
                    className="text-muted-foreground hover:text-foreground rounded-md px-2 py-1 text-[11px] font-semibold"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={submit}
                    disabled={!name.trim() || creating}
                    className="border-border-subtle bg-surface-1 text-foreground hover:bg-surface-2 inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11px] font-semibold transition disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {creating ? <AverQelLoader size={11} className="animate-spin" /> : null}
                    Add workspace
                  </button>
                </div>
              </div>
            ) : (
              <>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setOpen(false);
                    setShowDirectoryPicker(true);
                  }}
                  className="text-foreground hover:bg-muted/80 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] font-semibold transition-colors"
                >
                  <FolderPlus size={12} />
                  Add workspace…
                </button>
                <button
                  type="button"
                  role="menuitem"
                  disabled={
                    checkingWorktree || worktreeAvailable !== true || creatingWorktree || creating
                  }
                  onClick={async () => {
                    setCreatingWorktree(true);
                    setWorktreeError(null);
                    try {
                      const wt = await createWorktree({ workspaceId: workspace?.id });
                      setOpen(false);
                      onCreateWorkspace(wt.name, wt.directory);
                    } catch (err) {
                      setWorktreeError(
                        err instanceof Error ? err.message : "Could not create git worktree.",
                      );
                    } finally {
                      setCreatingWorktree(false);
                    }
                  }}
                  className="text-foreground hover:bg-muted/80 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] font-semibold transition-colors disabled:opacity-50"
                >
                  {checkingWorktree || creatingWorktree ? (
                    <AverQelLoader size={12} className="animate-spin" />
                  ) : (
                    <GitBranch size={12} />
                  )}
                  {checkingWorktree ? "Checking Git repository…" : "New isolated git worktree"}
                </button>
                {onOpenHandoff ? (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setOpen(false);
                      onOpenHandoff();
                    }}
                    className="text-foreground hover:bg-muted/80 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] font-semibold transition-colors"
                  >
                    <ArrowRightLeft size={12} />
                    Hand off / Move session…
                  </button>
                ) : null}
                {!checkingWorktree && worktreeError ? (
                  <p className="px-2.5 py-1 text-[11px] text-red-600 dark:text-red-400">
                    {worktreeError}
                  </p>
                ) : null}
              </>
            )}
          </div>
        </div>
      ) : null}

      <SelectWorkspaceDirectoryModal
        open={showDirectoryPicker}
        busy={creating}
        onClose={() => setShowDirectoryPicker(false)}
        onSelect={(path, selectedName) => {
          onCreateWorkspace(selectedName, path);
        }}
      />
    </div>
  );
}
