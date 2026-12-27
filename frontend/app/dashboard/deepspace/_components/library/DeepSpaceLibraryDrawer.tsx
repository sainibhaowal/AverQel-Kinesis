"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { motion } from "framer-motion";
import {
  ArrowLeft,
  Check,
  FileCode2,
  FileText,
  FolderOpen,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Save,
  Trash2,
  Upload,
  X,
  Clipboard,
  ClipboardPaste,
  Scissors,
  FolderPlus,
  FilePlus2,
  Download,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";

import { fetchWithAuth, uploadWithAuthProgress } from "@/lib/api";
import { stageNativeFileForDrag } from "@/app/dashboard/deepspace/_lib/workspace/native-file-drag";

import ConfirmationModal from "@/app/components/ui/overlays/ConfirmationModal";
import {
  deletePersistedUpload,
  getPersistedUpload,
  savePersistedUpload,
} from "../../_lib/workspace/library-uploads";

import DeepSpaceLibraryFileWorkspace from "./DeepSpaceLibraryFileWorkspace";
import DeepSpaceVisualArtifactWorkspace, {
  isVisualArtifactDocument,
} from "./DeepSpaceVisualArtifactWorkspace";
import type { StructuredBlock } from "../../_lib/streaming/deepspace-stream";

import {
  LibraryFile,
  LibraryFolder,
  ArchiveSelection,
  UploadItem,
  LibraryUpload,
  DeepSpaceLibraryDrawerProps,
  LIBRARY_FILES_COLLAPSED_KEY,
  MAX_BINARY_BROWSER_PREVIEW_BYTES,
  MAX_LIBRARY_EDITABLE_BYTES,
  NativeFileDragSession,
  UploadCancelButton,
} from "./library-drawer/library-drawer-shared";
import { useLibraryDrawer } from "./library-drawer/useLibraryDrawer";

export default function DeepSpaceLibraryDrawer({
  open,
  embedded = false,
  conversationId,
  onClose,
  onVisualArtifactChange,
}: DeepSpaceLibraryDrawerProps) {
  const [files, setFiles] = useState<LibraryFile[]>([]);
  const [folders, setFolders] = useState<LibraryFolder[]>([]);
  const [currentFolderId, setCurrentFolderId] = useState<string | null>(null);
  const [folderStack, setFolderStack] = useState<string[]>([]);
  const {
    actionError,
    archiveSelection,
    cancelUploadRef,
    clipboardFile,
    clipboardMode,
    createFile,
    createFolder,
    deleteFile,
    deleteFolder,
    deleteFolderTarget,
    deleteTarget,
    deletingId,
    downloadFile,
    draft,
    dragActive,
    draggedEntry,
    draggedEntryRef,
    drawerWidth,
    dropTargetFolderId,
    exportFile,
    exportSelectedFiles,
    filesPanelRef,
    filesPanelWidth,
    finishNativeFileDrag,
    folderRenameValue,
    handleClipboardPaste,
    handleVisualArtifactChange,
    importFiles,
    importing,
    isFilesCollapsed,
    isResizingFilesPanel,
    loading,
    moveEntryToFolder,
    movingEntryId,
    newFileName,
    newFolderName,
    openArchiveEntry,
    pasteFile,
    prepareNativeFileDrag,
    previewUrl,
    renameFile,
    renameFolder,
    renameValue,
    renamingFolderId,
    renamingId,
    saveFile,
    saving,
    selectFile,
    selected,
    selectedFileIds,
    selectedLabel,
    setActionError,
    setArchiveSelection,
    setClipboardFile,
    setClipboardMode,
    setDeleteFolderTarget,
    setDeleteTarget,
    setDraft,
    setDragActive,
    setDraggedEntry,
    setDrawerWidth,
    setDropTargetFolderId,
    setFilesPanelWidth,
    setFolderRenameValue,
    setIsResizingFilesPanel,
    setNewFileName,
    setNewFolderName,
    setPreviewUrl,
    setRenameValue,
    setRenamingFolderId,
    setRenamingId,
    setSelected,
    setSelectedFileIds,
    startNativeFileDrag,
    startRename,
    toggleFilesCollapsed,
    uploadItems,
  } = useLibraryDrawer({ open, embedded, conversationId, onClose, onVisualArtifactChange });

  const fileList = (
    <motion.div
      key={currentFolderId ?? "library-root"}
      initial={{ opacity: 0, x: 10 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.16, ease: "easeOut" }}
      className={`custom-scrollbar min-h-0 flex-1 overflow-y-auto p-2 ${dragActive ? "bg-primary/[0.06]" : ""}`}
      onDragEnter={(event) => {
        event.preventDefault();
        setDragActive(true);
      }}
      onDragOver={(event) => {
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
        setDragActive(true);
      }}
      onDragLeave={(event) => {
        if (event.currentTarget === event.target) setDragActive(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        event.stopPropagation();
        setDragActive(false);
        if (event.dataTransfer.files.length) void importFiles(event.dataTransfer.files);
      }}
      onPaste={handleClipboardPaste}
    >
      <div className="mb-3 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="text-foreground/45 text-[9px] font-bold tracking-[0.16em] uppercase">
            Library actions
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={!clipboardFile}
              onClick={() => void pasteFile()}
              title={clipboardMode === "move" ? "Move file here" : "Paste copied file here"}
              aria-label={clipboardMode === "move" ? "Move file here" : "Paste copied file here"}
              className="border-glass-border bg-surface-1 text-primary hover:bg-surface-2 inline-flex h-8 w-8 items-center justify-center rounded-lg border transition disabled:cursor-not-allowed disabled:opacity-35"
            >
              <ClipboardPaste size={13} />
            </button>
            <label className="border-primary/25 bg-primary/[0.08] text-primary hover:bg-primary/[0.14] inline-flex min-h-8 flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-3 text-[10px] font-bold transition sm:flex-none">
              {importing ? (
                <AverQelLoader size={13} className="animate-spin" />
              ) : (
                <Upload size={13} />
              )}
              <span>{importing ? "Importing…" : "Import files"}</span>
              <input
                type="file"
                multiple
                className="sr-only"
                disabled={importing}
                onChange={(event) => {
                  // Copy the FileList before clearing the input.  Some browsers
                  // clear the FileList immediately when value is reset, which
                  // made the button appear to do nothing while drag/drop still
                  // worked.
                  const files = Array.from(event.target.files ?? []);
                  event.target.value = "";
                  if (files.length) void importFiles(files);
                }}
              />
            </label>
          </div>
        </div>
        <div className="relative grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {currentFolderId ? (
            <button
              type="button"
              onClick={() => {
                const next = [...folderStack];
                next.pop();
                setFolderStack(next);
                setCurrentFolderId(next.length ? next[next.length - 1] : null);
                setSelected(null);
                setDraft("");
              }}
              aria-label="Back to parent folder"
              className="text-foreground/55 hover:bg-surface-2 hover:text-primary absolute mt-1 ml-1 rounded-md p-1.5 transition"
              title="Back to parent folder"
            >
              <ArrowLeft size={13} />
            </button>
          ) : null}
          <form
            onSubmit={createFolder}
            className={`border-glass-border bg-surface-0/60 flex min-w-0 items-center gap-1 rounded-lg border p-1 ${currentFolderId ? "pl-8" : ""}`}
          >
            <input
              value={newFolderName}
              onChange={(event) => setNewFolderName(event.target.value)}
              placeholder="New folder"
              aria-label="New folder name"
              className="text-foreground placeholder:text-foreground/35 min-w-0 flex-1 bg-transparent px-2 py-1.5 text-[10px] outline-none"
            />
            <button
              type="submit"
              title="Create folder"
              aria-label="Create folder"
              className="border-glass-border bg-surface-1 text-primary hover:bg-surface-2 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border transition"
            >
              <FolderPlus size={12} />
            </button>
          </form>
          <form
            onSubmit={createFile}
            className="border-glass-border bg-surface-0/60 flex min-w-0 items-center gap-1 rounded-lg border p-1"
          >
            <input
              value={newFileName}
              onChange={(event) => setNewFileName(event.target.value)}
              placeholder="New file.md"
              aria-label="New file name"
              className="text-foreground placeholder:text-foreground/35 min-w-0 flex-1 bg-transparent px-2 py-1.5 text-[10px] outline-none"
            />
            <button
              type="submit"
              title="Create file"
              aria-label="Create file"
              className="border-glass-border bg-surface-1 text-primary hover:bg-surface-2 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border transition"
            >
              <FilePlus2 size={12} />
            </button>
          </form>
        </div>
      </div>
      <div
        className={`mb-2 rounded-lg border border-dashed px-3 py-2 text-center text-[10px] transition ${dragActive ? "border-primary/70 bg-primary/[0.08] text-primary" : "border-glass-border text-foreground/45"}`}
      >
        Drop multiple files here or paste copied files with Ctrl/Cmd+V
      </div>
      {files.length ? (
        <div className="border-glass-border bg-surface-1/40 mb-2 flex items-center justify-between gap-2 rounded-lg border px-2 py-1.5">
          <button
            type="button"
            onClick={() =>
              setSelectedFileIds((current) =>
                current.size === files.length ? new Set() : new Set(files.map((file) => file.id)),
              )
            }
            className="text-foreground/55 hover:text-primary text-[10px] transition"
          >
            {selectedFileIds.size === files.length ? "Clear selection" : "Select all"}
          </button>
          <button
            type="button"
            disabled={selectedFileIds.size === 0}
            onClick={() => void exportSelectedFiles()}
            className="border-glass-border bg-surface-2 text-primary inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[10px] font-semibold transition disabled:cursor-not-allowed disabled:opacity-40"
            title="Download selected files; multiple files are packaged as a ZIP"
          >
            <Download size={12} />
            {selectedFileIds.size > 1 ? "Export selected" : "Download selected"}
          </button>
        </div>
      ) : null}
      {uploadItems.length
        ? (() => {
            const total = uploadItems.reduce((sum, item) => sum + item.size, 0);
            const loaded = uploadItems.reduce(
              (sum, item) => sum + Math.min(item.loaded, item.size),
              0,
            );
            const percent = total ? Math.round((loaded / total) * 100) : 0;
            return (
              <div className="border-glass-border bg-surface-1/60 mb-2 rounded-lg border p-2">
                <div className="text-foreground/65 mb-1 flex items-center justify-between text-[10px]">
                  <span>Uploading {uploadItems.length} file(s)</span>
                  <span>{percent}%</span>
                </div>
                <div className="bg-surface-0 h-1.5 overflow-hidden rounded-full">
                  <div
                    className="bg-primary h-full transition-[width]"
                    style={{ width: `${percent}%` }}
                  />
                </div>
                <div className="mt-2 max-h-28 space-y-1 overflow-auto">
                  {uploadItems.map((item) => (
                    <div key={item.id} className="flex items-center gap-2 text-[10px]">
                      <span className="text-foreground/60 min-w-0 flex-1 truncate">
                        {item.name}
                      </span>
                      <span
                        className={
                          item.status === "error"
                            ? "text-rose-300"
                            : item.status === "complete"
                              ? "text-emerald-300"
                              : item.status === "cancelled"
                                ? "text-foreground/40"
                                : "text-foreground/40"
                        }
                      >
                        {item.status === "error"
                          ? "failed"
                          : item.status === "complete"
                            ? "Done"
                            : item.status === "cancelled"
                              ? "cancelled"
                              : item.status === "processing"
                                ? "processing"
                                : `${Math.round((item.loaded / Math.max(item.size, 1)) * 100)}%`}
                      </span>
                      {(item.status === "queued" ||
                        item.status === "uploading" ||
                        item.status === "processing") &&
                      item.uploadId ? (
                        <UploadCancelButton
                          item={item}
                          onCancel={(uploadItem) =>
                            cancelUploadRef.current?.(uploadItem) ?? Promise.resolve()
                          }
                        />
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
            );
          })()
        : null}
      {loading && !files.length ? (
        <div className="flex justify-center p-5">
          <AverQelLoader size={16} className="text-primary animate-spin" />
        </div>
      ) : null}
      {files.length === 0 && !loading ? (
        <p className="text-foreground/45 px-2 py-4 text-center text-[11px] leading-5">
          Import a file, save a named copy from the note editor, or ask DeepSpace to create a named
          file.
        </p>
      ) : null}
      {actionError ? (
        <p className="mb-2 rounded-lg border border-rose-300/15 bg-rose-300/[0.06] px-2 py-1.5 text-[10px] leading-4 text-rose-200">
          {actionError}
        </p>
      ) : null}
      {folders.map((folder) => (
        <div
          key={folder.id}
          draggable
          onDragStart={(event) => {
            const entry = { kind: "folder" as const, id: folder.id, name: folder.name };
            draggedEntryRef.current = entry;
            setDraggedEntry(entry);
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain", folder.id);
          }}
          onDragEnd={() => {
            setDraggedEntry(null);
            draggedEntryRef.current = null;
            setDropTargetFolderId(null);
          }}
          onDragOver={(event) => {
            const entry = draggedEntryRef.current;
            if (!entry || entry.id === folder.id) return;
            event.preventDefault();
            event.dataTransfer.dropEffect =
              entry.kind === "file" && (event.ctrlKey || event.metaKey) ? "copy" : "move";
            setDropTargetFolderId(folder.id);
          }}
          onDragLeave={() =>
            setDropTargetFolderId((current) => (current === folder.id ? null : current))
          }
          onDrop={(event) => {
            event.preventDefault();
            event.stopPropagation();
            const entry = draggedEntryRef.current ?? draggedEntry;
            if (entry) {
              const mode =
                entry.kind === "file" && (event.ctrlKey || event.metaKey) ? "copy" : "move";
              void moveEntryToFolder(entry, folder.id, mode);
            }
          }}
          className={`hover:bg-surface-2 mb-1 flex items-center rounded-lg transition-colors duration-200 ${dropTargetFolderId === folder.id ? "bg-primary/[0.12] ring-primary/40 ring-1" : ""}`}
        >
          {renamingFolderId === folder.id ? (
            <form
              className="flex min-w-0 flex-1 gap-1 px-2 py-1"
              onSubmit={(event) => {
                event.preventDefault();
                void renameFolder(folder);
              }}
            >
              <input
                autoFocus
                value={folderRenameValue}
                onChange={(event) => setFolderRenameValue(event.target.value)}
                className="border-glass-border bg-surface-0 text-foreground min-w-0 flex-1 rounded border px-2 py-1 text-[10px] outline-none"
              />
              <button type="submit" className="text-primary p-1">
                <Check size={12} />
              </button>
            </form>
          ) : (
            <>
              <button
                type="button"
                onClick={() => {
                  setFolderStack((stack) => [...stack, folder.id]);
                  setCurrentFolderId(folder.id);
                  setSelected(null);
                  setDraft("");
                }}
                draggable
                onDragStart={(event) => {
                  const entry = { kind: "folder" as const, id: folder.id, name: folder.name };
                  draggedEntryRef.current = entry;
                  setDraggedEntry(entry);
                  event.dataTransfer.effectAllowed = "move";
                  event.dataTransfer.setData("text/plain", folder.id);
                }}
                className="text-foreground/70 hover:text-primary flex min-w-0 flex-1 items-center gap-2 rounded-lg px-2 py-2 text-left text-[11px] transition-colors duration-200"
              >
                <FolderOpen size={14} className="text-primary shrink-0" />
                <span className="truncate">{folder.name}</span>
              </button>
              <button
                type="button"
                title="Rename folder"
                onClick={() => {
                  setRenamingFolderId(folder.id);
                  setFolderRenameValue(folder.name);
                }}
                className="text-foreground/40 hover:text-primary p-1"
              >
                <Pencil size={11} />
              </button>
              <button
                type="button"
                title="Delete folder"
                onClick={() => setDeleteFolderTarget(folder)}
                className="text-foreground/40 mr-1 p-1 hover:text-rose-200"
              >
                <Trash2 size={11} />
              </button>
            </>
          )}
        </div>
      ))}
      {files.map((file) => (
        <div
          key={file.id}
          draggable
          onDragStart={(event) => {
            const entry = { kind: "file" as const, id: file.id, name: file.name };
            draggedEntryRef.current = entry;
            setDraggedEntry(entry);
            event.dataTransfer.effectAllowed = "copyMove";
            event.dataTransfer.setData("text/plain", file.id);
          }}
          onDragEnd={() => {
            setDraggedEntry(null);
            draggedEntryRef.current = null;
            setDropTargetFolderId(null);
          }}
          className={`hover:bg-surface-2 mb-1 rounded-lg transition-colors duration-200 ${movingEntryId === file.id ? "opacity-50" : ""}`}
        >
          <div className="flex cursor-grab items-center gap-0.5 active:cursor-grabbing">
            <input
              type="checkbox"
              checked={selectedFileIds.has(file.id)}
              onChange={(event) => {
                event.stopPropagation();
                setSelectedFileIds((current) => {
                  const next = new Set(current);
                  if (event.target.checked) next.add(file.id);
                  else next.delete(file.id);
                  return next;
                });
              }}
              onClick={(event) => event.stopPropagation()}
              aria-label={`Select ${file.name} for download`}
              className="accent-primary mx-0.5 h-3 w-3 shrink-0 cursor-pointer"
            />
            <button
              type="button"
              onClick={() => {
                setClipboardFile(file);
                setClipboardMode("copy");
              }}
              aria-label={`Copy ${file.name}`}
              title="Copy file"
              className="text-foreground/40 hover:bg-surface-2 hover:text-primary rounded-md p-1.5 transition"
            >
              <Clipboard size={12} />
            </button>
            <button
              type="button"
              onClick={() => {
                setClipboardFile(file);
                setClipboardMode("move");
              }}
              aria-label={`Cut ${file.name}`}
              title="Move file"
              className="text-foreground/40 hover:bg-surface-2 hover:text-primary rounded-md p-1.5 transition"
            >
              <Scissors size={12} />
            </button>
            <button
              type="button"
              draggable
              onDragStart={(event) => {
                const entry = { kind: "file" as const, id: file.id, name: file.name };
                draggedEntryRef.current = entry;
                setDraggedEntry(entry);
                event.dataTransfer.effectAllowed = "copyMove";
                event.dataTransfer.setData("text/plain", file.id);
              }}
              onClick={() => void selectFile(file)}
              className="text-foreground/65 hover:bg-surface-2 hover:text-primary flex min-w-0 flex-1 items-center gap-2 rounded-l-lg px-2 py-2 text-left text-[11px] transition"
            >
              {file.name.endsWith(".py") ||
              file.name.endsWith(".ts") ||
              file.name.endsWith(".js") ? (
                <FileCode2 size={14} className="text-primary shrink-0" />
              ) : (
                <FileText size={14} className="text-primary shrink-0 opacity-80" />
              )}
              <span className="min-w-0 flex-1 truncate">{file.name}</span>
            </button>
            <button
              type="button"
              draggable={typeof window !== "undefined" && Boolean(window.electron?.fileDrag)}
              onPointerEnter={() => prepareNativeFileDrag(file)}
              onFocus={() => prepareNativeFileDrag(file)}
              onDragStart={(event) => startNativeFileDrag(file, event)}
              onDragEnd={() => finishNativeFileDrag(file.id)}
              onClick={() => void downloadFile(file)}
              aria-label={`Download ${file.name}`}
              title="Download file, or drag this button to export it to the desktop"
              className="text-foreground/40 hover:bg-surface-2 hover:text-primary rounded-md p-1.5 transition"
            >
              <Download size={12} />
            </button>
            <button
              type="button"
              onClick={() => startRename(file)}
              aria-label={`Rename ${file.name}`}
              title="Rename file"
              className="text-foreground/40 hover:bg-surface-2 hover:text-primary rounded-md p-1.5 transition"
            >
              <Pencil size={12} />
            </button>
            <button
              type="button"
              disabled={deletingId === file.id}
              onClick={() => setDeleteTarget(file)}
              aria-label={`Delete ${file.name}`}
              title="Delete file"
              className="text-foreground/40 mr-1 rounded-md p-1.5 transition hover:bg-rose-300/10 hover:text-rose-200 disabled:opacity-40"
            >
              {deletingId === file.id ? (
                <AverQelLoader size={12} className="animate-spin" />
              ) : (
                <Trash2 size={12} />
              )}
            </button>
          </div>
          {renamingId === file.id ? (
            <form
              className="flex gap-1 px-2 pb-2"
              onSubmit={(event) => {
                event.preventDefault();
                void renameFile(file);
              }}
            >
              <input
                autoFocus
                value={renameValue}
                onChange={(event) => setRenameValue(event.target.value)}
                aria-label="New file name"
                className="border-glass-border bg-surface-0 text-foreground focus:border-primary/60 min-w-0 flex-1 rounded-md border px-2 py-1 text-[11px] outline-none"
              />
              <button
                type="submit"
                disabled={saving}
                aria-label="Save new file name"
                className="border-glass-border bg-surface-2 text-primary rounded-md border p-1 disabled:opacity-50"
              >
                <Check size={13} />
              </button>
              <button
                type="button"
                onClick={() => {
                  setRenamingId(null);
                  setActionError(null);
                }}
                aria-label="Cancel rename"
                className="text-foreground/45 hover:bg-surface-2 hover:text-foreground rounded-md p-1"
              >
                <X size={13} />
              </button>
            </form>
          ) : null}
        </div>
      ))}
    </motion.div>
  );
  if (!open) return null;

  return (
    <div
      className={
        embedded
          ? "bg-surface-0 relative flex h-full w-full min-w-0 flex-col overflow-hidden"
          : "bg-surface-0 border-glass-border absolute inset-y-0 left-0 z-50 flex max-w-[92vw] min-w-[16rem] flex-col border-r shadow-[24px_0_70px_rgba(0,0,0,0.45)] backdrop-blur-xl"
      }
      style={embedded ? undefined : { width: drawerWidth }}
    >
      {!embedded ? (
        <div
          role="separator"
          aria-label="Resize DeepSpace Library"
          onPointerDown={(event) => {
            event.preventDefault();
            const startX = event.clientX;
            const startWidth = drawerWidth;
            const resize = (move: PointerEvent) => {
              const maximum = Math.min(680, Math.floor(window.innerWidth * 0.92));
              setDrawerWidth(Math.max(256, Math.min(maximum, startWidth + move.clientX - startX)));
            };
            const stop = () => {
              window.removeEventListener("pointermove", resize);
              window.removeEventListener("pointerup", stop);
            };
            window.addEventListener("pointermove", resize);
            window.addEventListener("pointerup", stop);
          }}
          className="bg-primary/0 hover:bg-primary/40 absolute inset-y-0 right-0 z-10 w-1 cursor-col-resize transition"
        />
      ) : null}
      <header className="border-glass-border bg-surface-1/40 flex items-center justify-between border-b px-3 py-3">
        <div className="text-foreground flex min-w-0 items-center gap-2 text-xs font-semibold">
          {selected && !embedded ? (
            <button
              type="button"
              onClick={() => {
                setSelected(null);
                setDraft("");
                setArchiveSelection(null);
              }}
              aria-label="Back to files"
              className="text-foreground/60 hover:bg-surface-2 hover:text-primary rounded-md p-1"
            >
              <ArrowLeft size={14} />
            </button>
          ) : (
            <FolderOpen size={15} className="text-primary shrink-0" />
          )}
          <span className="truncate">{selectedLabel}</span>
        </div>
        <div className="flex items-center gap-1">
          {selected ? (
            <button
              type="button"
              onClick={() => void downloadFile(selected)}
              className="border-glass-border bg-surface-2 text-primary inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-semibold"
              title="Download this file"
            >
              <Download size={12} /> Download
            </button>
          ) : null}
          {selected ? (
            <select
              aria-label="Export file format"
              defaultValue="original"
              onChange={(event) => {
                const format = event.target.value as
                  | "original"
                  | "txt"
                  | "md"
                  | "pdf"
                  | "docx"
                  | "pptx"
                  | "xlsx";
                if (format !== "original") void exportFile(selected, format);
              }}
              className="border-glass-border bg-surface-2 text-foreground/70 rounded-lg border px-1.5 py-1 text-[10px]"
            >
              <option value="original">Export…</option>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
              <option value="pptx">PPTX</option>
              <option value="md">Markdown</option>
              <option value="txt">Text</option>
              <option value="xlsx">XLSX</option>
            </select>
          ) : null}
          {selected &&
          (!selected.is_binary ||
            [
              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              "application/vnd.openxmlformats-officedocument.presentationml.presentation",
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ].includes(selected.content_type)) ? (
            <button
              type="button"
              disabled={saving}
              onClick={() => void saveFile()}
              className="border-glass-border bg-surface-2 text-primary inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10px] font-semibold disabled:opacity-50"
            >
              <Save size={12} /> Save
            </button>
          ) : null}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close library"
            className="text-foreground/50 hover:bg-surface-2 hover:text-foreground rounded-md p-1"
          >
            <X size={15} />
          </button>
        </div>
      </header>
      {embedded ? (
        <div className="flex min-h-0 flex-1">
          <aside
            ref={filesPanelRef}
            className={`border-glass-border relative flex min-h-0 shrink-0 flex-col border-r ${isFilesCollapsed ? "w-11" : isResizingFilesPanel ? "transition-none" : "transition-[width] duration-200 ease-out"}`}
            style={isFilesCollapsed ? undefined : { width: `min(${filesPanelWidth}px, 100%)` }}
          >
            <div
              className={`border-glass-border text-foreground/50 flex items-center border-b py-2 text-[10px] font-semibold tracking-[0.16em] uppercase ${
                isFilesCollapsed ? "justify-center px-1" : "justify-between px-3"
              }`}
            >
              {!isFilesCollapsed ? <span>Files</span> : null}
              <button
                type="button"
                onClick={toggleFilesCollapsed}
                aria-expanded={!isFilesCollapsed}
                aria-label={isFilesCollapsed ? "Expand files" : "Collapse files"}
                title={isFilesCollapsed ? "Expand files" : "Collapse files"}
                className="text-foreground/55 hover:bg-surface-2 hover:text-primary rounded-md p-1 transition"
              >
                {isFilesCollapsed ? <PanelLeftOpen size={14} /> : <PanelLeftClose size={14} />}
              </button>
            </div>
            {!isFilesCollapsed ? fileList : null}
            {!isFilesCollapsed ? (
              <div
                role="separator"
                aria-label="Resize Library files panel"
                title="Resize files panel"
                onPointerDown={(event) => {
                  event.preventDefault();
                  event.currentTarget.setPointerCapture?.(event.pointerId);
                  setIsResizingFilesPanel(true);
                  const startX = event.clientX;
                  const startWidth = filesPanelWidth;
                  let latestWidth = startWidth;
                  let frame: number | null = null;
                  const maxWidth = () =>
                    Math.max(220, Math.min(560, Math.floor(window.innerWidth * 0.45)));
                  const applyWidth = (width: number) => {
                    latestWidth = Math.max(220, Math.min(maxWidth(), width));
                    if (frame !== null) window.cancelAnimationFrame(frame);
                    frame = window.requestAnimationFrame(() => {
                      if (filesPanelRef.current) {
                        filesPanelRef.current.style.width = `${latestWidth}px`;
                      }
                      frame = null;
                    });
                  };
                  const resize = (move: PointerEvent) => {
                    applyWidth(startWidth + move.clientX - startX);
                  };
                  const stop = () => {
                    if (frame !== null) window.cancelAnimationFrame(frame);
                    setFilesPanelWidth(latestWidth);
                    setIsResizingFilesPanel(false);
                    window.removeEventListener("pointermove", resize);
                    window.removeEventListener("pointerup", stop);
                    window.removeEventListener("pointercancel", stop);
                  };
                  window.addEventListener("pointermove", resize);
                  window.addEventListener("pointerup", stop);
                  window.addEventListener("pointercancel", stop);
                }}
                className="bg-primary/0 hover:bg-primary/40 absolute inset-y-0 right-[-3px] z-20 w-1.5 cursor-col-resize touch-none transition-colors"
              />
            ) : null}
          </aside>
          <section className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden p-3">
            {selected ? (
              isVisualArtifactDocument(draft) ? (
                <DeepSpaceVisualArtifactWorkspace
                  key={`${selected.id}:visual`}
                  value={draft}
                  onChange={setDraft}
                  onBlockChange={handleVisualArtifactChange}
                />
              ) : (
                <DeepSpaceLibraryFileWorkspace
                  key={`${selected.id}:${archiveSelection?.name ?? "archive"}`}
                  name={archiveSelection?.name ?? selected.name}
                  contentType={archiveSelection?.contentType ?? selected.content_type}
                  value={draft}
                  onChange={setDraft}
                  previewUrl={previewUrl}
                  archiveEntries={archiveSelection ? null : selected.archive_entries}
                  onArchiveEntrySelect={archiveSelection ? undefined : openArchiveEntry}
                  archiveEntryName={archiveSelection?.name}
                  onArchiveBack={
                    archiveSelection
                      ? () => {
                          setArchiveSelection(null);
                          setPreviewUrl(null);
                          setDraft(selected.extracted_text ?? "");
                        }
                      : undefined
                  }
                  readOnly={Boolean(
                    selected.content_truncated ||
                    (selected.is_binary && selected.size_bytes > MAX_LIBRARY_EDITABLE_BYTES),
                  )}
                  contentTruncated={Boolean(selected.content_truncated)}
                  sizeBytes={selected.size_bytes}
                  csvPageUrl={
                    selected.content_type === "text/csv" ||
                    selected.content_type === "text/x-csv" ||
                    selected.content_type === "text/tab-separated-values"
                      ? `/deepspace/library/${conversationId}/files/${selected.id}/csv-page`
                      : null
                  }
                />
              )
            ) : (
              <div className="border-glass-border bg-surface-1/40 text-foreground/45 flex min-h-0 flex-1 items-center justify-center rounded-xl border border-dashed px-6 text-center text-xs">
                Select a file to edit and preview it here.
              </div>
            )}
          </section>
        </div>
      ) : selected ? (
        <section className="flex min-h-0 flex-1 flex-col overflow-auto p-3">
          {isVisualArtifactDocument(draft) ? (
            <DeepSpaceVisualArtifactWorkspace
              key={`${selected.id}:visual`}
              value={draft}
              onChange={setDraft}
              onBlockChange={handleVisualArtifactChange}
            />
          ) : (
            <DeepSpaceLibraryFileWorkspace
              key={`${selected.id}:${archiveSelection?.name ?? "archive"}`}
              name={archiveSelection?.name ?? selected.name}
              contentType={archiveSelection?.contentType ?? selected.content_type}
              value={draft}
              onChange={setDraft}
              previewUrl={previewUrl}
              archiveEntries={archiveSelection ? null : selected.archive_entries}
              onArchiveEntrySelect={archiveSelection ? undefined : openArchiveEntry}
              archiveEntryName={archiveSelection?.name}
              onArchiveBack={
                archiveSelection
                  ? () => {
                      setArchiveSelection(null);
                      setPreviewUrl(null);
                      setDraft(selected.extracted_text ?? "");
                    }
                  : undefined
              }
              readOnly={Boolean(
                selected.content_truncated ||
                (selected.is_binary && selected.size_bytes > MAX_LIBRARY_EDITABLE_BYTES),
              )}
              contentTruncated={Boolean(selected.content_truncated)}
              sizeBytes={selected.size_bytes}
              csvPageUrl={
                selected.content_type === "text/csv" ||
                selected.content_type === "text/x-csv" ||
                selected.content_type === "text/tab-separated-values"
                  ? `/deepspace/library/${conversationId}/files/${selected.id}/csv-page`
                  : null
              }
            />
          )}
        </section>
      ) : (
        fileList
      )}
      <ConfirmationModal
        isOpen={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        onConfirm={async () => {
          if (!deleteTarget) return;
          const deleted = await deleteFile(deleteTarget);
          if (deleted) setDeleteTarget(null);
        }}
        title="Delete library file?"
        message={
          deleteTarget
            ? `Delete “${deleteTarget.name}”? This file and its contents cannot be recovered.`
            : ""
        }
        confirmLabel="Delete file"
        cancelLabel="Keep file"
        variant="danger"
        loading={deleteTarget !== null && deletingId === deleteTarget.id}
      />
      <ConfirmationModal
        isOpen={deleteFolderTarget !== null}
        onClose={() => setDeleteFolderTarget(null)}
        onConfirm={async () => {
          if (!deleteFolderTarget) return;
          await deleteFolder(deleteFolderTarget);
          setDeleteFolderTarget(null);
        }}
        title="Delete library folder?"
        message={
          deleteFolderTarget ? `Delete “${deleteFolderTarget.name}” and everything inside it?` : ""
        }
        confirmLabel="Delete folder"
        cancelLabel="Keep folder"
        variant="danger"
      />
    </div>
  );
}
