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
} from "../../../_lib/workspace/library-uploads";

import DeepSpaceLibraryFileWorkspace from "../DeepSpaceLibraryFileWorkspace";
import DeepSpaceVisualArtifactWorkspace, {
  isVisualArtifactDocument,
} from "../DeepSpaceVisualArtifactWorkspace";
import type { StructuredBlock } from "../../../_lib/streaming/deepspace-stream";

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
} from "./library-drawer-shared";

export function useLibraryDrawer({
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
  const [selected, setSelected] = useState<LibraryFile | null>(null);
  const selectedFileIdRef = useRef<string | null>(null);
  const selectFileRef = useRef<(file: LibraryFile) => Promise<void>>(async () => {});
  const [selectedFileIds, setSelectedFileIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState("");
  const [drawerWidth, setDrawerWidth] = useState(320);
  const [isFilesCollapsed, setIsFilesCollapsed] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [uploadItems, setUploadItems] = useState<UploadItem[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<LibraryFile | null>(null);
  const [deleteFolderTarget, setDeleteFolderTarget] = useState<LibraryFolder | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [newFolderName, setNewFolderName] = useState("");
  const [newFileName, setNewFileName] = useState("");
  const [renamingFolderId, setRenamingFolderId] = useState<string | null>(null);
  const [folderRenameValue, setFolderRenameValue] = useState("");
  const [clipboardFile, setClipboardFile] = useState<LibraryFile | null>(null);
  const [clipboardMode, setClipboardMode] = useState<"copy" | "move">("copy");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [archiveSelection, setArchiveSelection] = useState<ArchiveSelection | null>(null);
  const [filesPanelWidth, setFilesPanelWidth] = useState(320);
  const [isResizingFilesPanel, setIsResizingFilesPanel] = useState(false);
  const [draggedEntry, setDraggedEntry] = useState<{
    kind: "file" | "folder";
    id: string;
    name: string;
  } | null>(null);
  const [dropTargetFolderId, setDropTargetFolderId] = useState<string | null>(null);
  const [movingEntryId, setMovingEntryId] = useState<string | null>(null);
  const uploadControllersRef = useRef<Record<string, AbortController>>({});
  const nativeFileDragSessionsRef = useRef(new Map<string, NativeFileDragSession>());
  const resumeUploadsRef = useRef<(() => Promise<void>) | null>(null);
  const cancelUploadRef = useRef<((item: UploadItem) => Promise<void>) | null>(null);
  const activeUploadIdsRef = useRef<Set<string>>(new Set());
  const draggedEntryRef = useRef<{
    kind: "file" | "folder";
    id: string;
    name: string;
  } | null>(null);
  const filesPanelRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    selectedFileIdRef.current = selected?.id ?? null;
  }, [selected?.id]);

  useEffect(() => {
    if (!embedded) return;
    try {
      const collapsed = window.localStorage.getItem(LIBRARY_FILES_COLLAPSED_KEY) === "true";
      queueMicrotask(() => setIsFilesCollapsed(collapsed));
    } catch {
      // Storage can be unavailable in privacy-restricted browser contexts.
    }
  }, [embedded]);

  useEffect(() => {
    queueMicrotask(() => {
      setCurrentFolderId(null);
      setFolderStack([]);
      setSelected(null);
      setSelectedFileIds(new Set());
      setDraft("");
    });
  }, [conversationId]);

  const toggleFilesCollapsed = () => {
    setIsFilesCollapsed((current) => {
      const next = !current;
      try {
        window.localStorage.setItem(LIBRARY_FILES_COLLAPSED_KEY, String(next));
      } catch {
        // Keep the in-memory toggle working when storage is unavailable.
      }
      return next;
    });
  };

  const refreshInFlightRef = useRef(false);

  const refresh = useCallback(async () => {
    if (!conversationId || refreshInFlightRef.current) return;
    refreshInFlightRef.current = true;
    setLoading(true);
    try {
      const query = currentFolderId
        ? `?parent_folder_id=${encodeURIComponent(currentFolderId)}`
        : "";
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/entries${query}`,
        {
          timeoutMs: 25_000,
          _suppressGlobalErrorToast: true,
        },
      )) as Response;
      if (!response.ok) return;
      const entries = (await response.json()) as { files: LibraryFile[]; folders: LibraryFolder[] };
      const nextFiles = entries.files ?? [];
      setFolders(entries.folders ?? []);
      setFiles(nextFiles);
      setSelectedFileIds((current) => {
        const visibleIds = new Set(nextFiles.map((file) => file.id));
        return new Set([...current].filter((id) => visibleIds.has(id)));
      });
      const selectedFileId = selectedFileIdRef.current;
      const retained = selectedFileId && nextFiles.some((file) => file.id === selectedFileId);
      if (!retained) {
        setDraft("");
        setArchiveSelection(null);
        setPreviewUrl(null);
        setSelected(nextFiles[0] ?? null);
      }
      // List refreshes intentionally omit content and extracted_text. Keep the
      // fully loaded selected record while it remains in the folder; replacing
      // it with the list item every reconciliation erased CSV/table previews.
    } catch {
      // Keep the current list on transient timeout/network errors.
    } finally {
      refreshInFlightRef.current = false;
      setLoading(false);
    }
  }, [conversationId, currentFolderId]);

  useEffect(() => {
    const onLibraryUpdated = (event: Event) => {
      const updatedConversationId = (event as CustomEvent<{ conversationId?: string }>).detail
        ?.conversationId;
      if (updatedConversationId === conversationId) void refresh();
    };
    window.addEventListener("deepspace-library-updated", onLibraryUpdated);
    return () => window.removeEventListener("deepspace-library-updated", onLibraryUpdated);
  }, [conversationId, refresh]);

  useEffect(() => {
    if (open) queueMicrotask(() => void refresh());
  }, [open, refresh]);

  useEffect(() => {
    if (open && conversationId) queueMicrotask(() => void resumeUploadsRef.current?.());
  }, [open, conversationId]);

  useEffect(() => {
    const handleLibraryChanged = () => {
      if (open) void refresh();
    };
    window.addEventListener("deepspace-library-changed", handleLibraryChanged);
    return () => window.removeEventListener("deepspace-library-changed", handleLibraryChanged);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open || !conversationId) return;
    // Server-side uploads and agent-created artifacts can complete after the
    // originating browser request. This bounded visible-tab reconciliation is
    // the lossless fallback when a live event is missed during reconnect.
    const reconcile = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    const interval = window.setInterval(reconcile, 5_000);
    document.addEventListener("visibilitychange", reconcile);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", reconcile);
    };
  }, [open, conversationId, currentFolderId]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectFile = async (file: LibraryFile) => {
    setSelected(file);
    if (!conversationId) {
      setDraft("");
      return;
    }
    setLoading(true);
    try {
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/files/${file.id}`,
        { timeoutMs: 30_000, _suppressGlobalErrorToast: true },
      )) as Response;
      if (!response.ok) return;
      const detail = (await response.json()) as LibraryFile;
      setSelected(detail);
      // Binary files keep `content` empty and store their searchable text in
      // `extracted_text`; prefer the latter so Office/PDF previews remain
      // useful even when the browser cannot render the original format.
      setDraft(detail.content || detail.extracted_text || "");
      setArchiveSelection(null);
      setPreviewUrl(null);
      // Do not transfer a large original back into the browser solely to make
      // a preview.  The worker has already produced a bounded searchable
      // preview; the original remains available through authenticated
      // download and sandbox analysis.
      if (detail.is_binary && detail.size_bytes <= MAX_BINARY_BROWSER_PREVIEW_BYTES) {
        const contentResponse = (await fetchWithAuth(
          `/deepspace/library/${conversationId}/files/${file.id}/content`,
          { timeoutMs: 30_000 },
        )) as Response;
        if (contentResponse.ok) {
          const blob = await contentResponse.blob();
          setPreviewUrl(URL.createObjectURL(blob));
        }
      }
    } catch {
      // Avoid unhandled ApiRequestTimeoutError crash overlay on slow file loads.
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    selectFileRef.current = selectFile;
  });

  useEffect(() => {
    const openRequestedFile = (event: Event) => {
      const fileId = (event as CustomEvent<{ fileId?: string }>).detail?.fileId;
      if (!fileId || !conversationId) return;
      void (async () => {
        const response = (await fetchWithAuth(
          `/deepspace/library/${conversationId}/files/${encodeURIComponent(fileId)}`,
          { timeoutMs: 8_000 },
        )) as Response;
        if (!response.ok) return;
        await selectFileRef.current((await response.json()) as LibraryFile);
      })();
    };
    window.addEventListener("deepspace-library-open", openRequestedFile);
    return () => window.removeEventListener("deepspace-library-open", openRequestedFile);
  }, [conversationId]);

  const openArchiveEntry = async (entry: { name: string; directory: boolean }) => {
    if (!conversationId || !selected || entry.directory) return;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/files/${selected.id}/archive/${entry.name.split("/").map(encodeURIComponent).join("/")}`,
      { timeoutMs: 30_000 },
    )) as Response;
    if (!response.ok) return;
    const extension = entry.name.split(".").pop()?.toLowerCase() ?? "";
    const textExtensions = new Set([
      "md",
      "mdx",
      "txt",
      "json",
      "yaml",
      "yml",
      "xml",
      "html",
      "htm",
      "css",
      "js",
      "ts",
      "tsx",
      "jsx",
      "py",
      "sql",
      "diff",
      "patch",
      "java",
      "go",
      "rs",
      "c",
      "cpp",
      "h",
    ]);
    const contentType =
      response.headers.get("content-type")?.split(";", 1)[0] ||
      (textExtensions.has(extension) ? "text/plain" : "application/octet-stream");
    setArchiveSelection({ name: entry.name, contentType });
    if (
      contentType.startsWith("text/") ||
      contentType.includes("json") ||
      contentType.includes("xml") ||
      contentType.includes("yaml") ||
      textExtensions.has(extension)
    ) {
      setPreviewUrl(null);
      setDraft(await response.text());
    } else {
      const blob = await response.blob();
      setDraft("");
      setPreviewUrl(URL.createObjectURL(blob));
    }
  };

  useEffect(
    () => () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    },
    [previewUrl],
  );

  const createFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    const name = newFolderName.trim();
    if (!conversationId || !name) return;
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/folders`, {
      method: "POST",
      body: JSON.stringify({ name, parent_folder_id: currentFolderId }),
    })) as Response;
    if (!response.ok) {
      setActionError("The folder could not be created.");
      return;
    }
    setNewFolderName("");
    await refresh();
  };

  const createFile = async (event: React.FormEvent) => {
    event.preventDefault();
    const name = newFileName.trim();
    if (!conversationId || !name) return;
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/files`, {
      method: "POST",
      body: JSON.stringify({
        name,
        parent_folder_id: currentFolderId,
        content_type: "text/markdown",
        content: "",
      }),
    })) as Response;
    if (!response.ok) {
      setActionError("The file could not be created.");
      return;
    }
    const created = (await response.json()) as LibraryFile;
    setNewFileName("");
    await refresh();
    await selectFile(created);
  };

  const pasteFile = async () => {
    if (!conversationId || !clipboardFile) return;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/files/${clipboardFile.id}/copy`,
      {
        method: "POST",
        body: JSON.stringify({ parent_folder_id: currentFolderId, mode: clipboardMode }),
      },
    )) as Response;
    if (!response.ok) {
      setActionError("The file could not be pasted here.");
      return;
    }
    setClipboardFile(null);
    await refresh();
  };

  const moveEntryToFolder = async (
    entry: { kind: "file" | "folder"; id: string; name: string },
    parentFolderId: string,
    mode: "move" | "copy" = "move",
  ) => {
    if (!conversationId || entry.id === parentFolderId) return;
    setMovingEntryId(entry.id);
    setActionError(null);
    try {
      const endpoint =
        entry.kind === "file"
          ? `/deepspace/library/${conversationId}/files/${entry.id}/copy`
          : `/deepspace/library/${conversationId}/folders/${entry.id}`;
      const response = (await fetchWithAuth(endpoint, {
        method: entry.kind === "file" ? "POST" : "PATCH",
        body: JSON.stringify(
          entry.kind === "file"
            ? { parent_folder_id: parentFolderId, mode }
            : { parent_folder_id: parentFolderId },
        ),
      })) as Response;
      if (!response.ok) {
        const message = entry.kind === "file" ? "file" : "folder";
        setActionError(`The ${message} could not be moved there.`);
        return;
      }
      await refresh();
    } finally {
      setMovingEntryId(null);
      setDraggedEntry(null);
      draggedEntryRef.current = null;
      setDropTargetFolderId(null);
    }
  };

  const renameFolder = async (folder: LibraryFolder) => {
    const name = folderRenameValue.trim();
    if (!conversationId || !name) return;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/folders/${folder.id}`,
      { method: "PATCH", body: JSON.stringify({ name }) },
    )) as Response;
    if (!response.ok) {
      setActionError("The folder could not be renamed.");
      return;
    }
    setRenamingFolderId(null);
    await refresh();
  };

  const deleteFolder = async (folder: LibraryFolder) => {
    if (!conversationId) return;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/folders/${folder.id}?recursive=true`,
      { method: "DELETE" },
    )) as Response;
    if (!response.ok) {
      setActionError("The folder could not be removed.");
      return;
    }
    await refresh();
  };

  const saveFileContent = async (content: string): Promise<boolean> => {
    if (!conversationId || !selected) return false;
    const editableBinaryTypes = new Set([
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ]);
    if (selected.is_binary && !editableBinaryTypes.has(selected.content_type)) return false;
    setSaving(true);
    try {
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/files/${selected.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({ content, expected_version: selected.version ?? 1 }),
        },
      )) as Response;
      if (!response.ok) {
        setActionError(
          response.status === 409
            ? "This artifact changed in another session. Reload it before saving."
            : "The file could not be saved.",
        );
        return false;
      }
      const file = (await response.json()) as LibraryFile;
      setSelected(file);
      await refresh();
      return true;
    } finally {
      setSaving(false);
    }
  };

  const saveFile = async () => {
    await saveFileContent(draft);
  };

  const handleVisualArtifactChange = async (block: StructuredBlock) => {
    // The visual workspace updates its draft before this callback. Persist its
    // editable canonical JSON first, then fan the same stable block id out to
    // the originating chat and note through the page-level synchronizer.
    const nextDraft = JSON.stringify(
      (() => {
        try {
          const document = JSON.parse(draft) as Record<string, unknown>;
          return {
            ...document,
            data: block,
            revision: (block as { revision?: number }).revision ?? document.revision,
          };
        } catch {
          return {
            block_id: block.id,
            schema_version: 1,
            revision: (block as { revision?: number }).revision ?? 0,
            kind: block.type,
            data: block,
          };
        }
      })(),
      null,
      2,
    );
    setDraft(nextDraft);
    const persisted = await saveFileContent(nextDraft);
    if (persisted) await onVisualArtifactChange?.(block);
  };

  const downloadBlobResponse = async (response: Response, fallbackName: string) => {
    if (!response.ok) {
      setActionError("The selected file(s) could not be downloaded.");
      return false;
    }
    const blob = await response.blob();
    const disposition = response.headers.get("content-disposition") ?? "";
    const filenameMatch = disposition.match(/filename\*?=(?:UTF-8''|\")?([^\";]+)/i);
    const filename = filenameMatch?.[1]
      ? decodeURIComponent(filenameMatch[1].replace(/\"/g, ""))
      : fallbackName;
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
    return true;
  };

  const downloadFile = async (file: LibraryFile) => {
    if (!conversationId) return;
    setActionError(null);
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/files/${file.id}/content?download=true`,
      { timeoutMs: 120_000 },
    )) as Response;
    await downloadBlobResponse(response, file.name);
  };

  const prepareNativeFileDrag = (file: LibraryFile) => {
    const api = window.electron?.fileDrag;
    if (!api) return;
    const existing = nativeFileDragSessionsRef.current.get(file.id);
    if (existing?.preparing) return;
    if (existing?.handle) return;
    if (existing?.expirationTimer) clearTimeout(existing.expirationTimer);

    for (const [otherFileId, otherSession] of nativeFileDragSessionsRef.current) {
      if (otherFileId === file.id) continue;
      otherSession.cancelled = true;
      if (otherSession.expirationTimer) clearTimeout(otherSession.expirationTimer);
      nativeFileDragSessionsRef.current.delete(otherFileId);
      if (otherSession.handle && !otherSession.released) {
        otherSession.released = true;
        void api.release(otherSession.handle);
      }
    }

    const session: NativeFileDragSession = existing ?? { cancelled: false, released: false };
    session.cancelled = false;
    session.released = false;
    session.handle = undefined;
    session.expirationTimer = undefined;
    nativeFileDragSessionsRef.current.set(file.id, session);
    setActionError(null);

    session.preparing = Promise.resolve().then(async () => {
      try {
        const handle = await stageNativeFileForDrag({
          file,
          conversationId,
          api,
          fetcher: fetchWithAuth,
          isCancelled: () => session.cancelled,
        });
        if (handle) {
          session.handle = handle;
          session.expirationTimer = setTimeout(() => {
            session.expirationTimer = undefined;
            if (nativeFileDragSessionsRef.current.get(file.id) !== session || session.cancelled)
              return;
            session.handle = undefined;
            session.released = true;
            void api.release(handle);
          }, 50_000);
        }
      } catch (error) {
        if (session.handle && !session.released) {
          session.released = true;
          await api.release(session.handle).catch(() => undefined);
        }
        if (!session.cancelled) {
          setActionError(
            error instanceof Error
              ? `${error.message} You can still use the Download button.`
              : "Native drag-out failed. You can still use the Download button.",
          );
        }
      } finally {
        session.preparing = undefined;
      }
    });
  };

  const startNativeFileDrag = (file: LibraryFile, event: DragEvent<HTMLButtonElement>) => {
    const api = window.electron?.fileDrag;
    if (!api) return;
    event.preventDefault();
    event.stopPropagation();
    const session = nativeFileDragSessionsRef.current.get(file.id);
    if (!session?.handle || session.cancelled || session.released) {
      if (session?.handle && !session.released) {
        session.released = true;
        void api.release(session.handle);
      }
      if (session) nativeFileDragSessionsRef.current.delete(file.id);
      prepareNativeFileDrag(file);
      setActionError("Preparing this file for native drag-out. Try dragging it again in a moment.");
      return;
    }

    if (session.expirationTimer) clearTimeout(session.expirationTimer);
    session.expirationTimer = undefined;
    session.starting = api.start(session.handle);
    void session.starting.catch((error: unknown) => {
      if (session.cancelled) return;
      setActionError(
        error instanceof Error
          ? `${error.message} You can still use the Download button.`
          : "Native drag-out failed. You can still use the Download button.",
      );
      finishNativeFileDrag(file.id);
    });
  };

  const finishNativeFileDrag = (fileId: string) => {
    const session = nativeFileDragSessionsRef.current.get(fileId);
    if (!session) return;
    session.cancelled = true;
    nativeFileDragSessionsRef.current.delete(fileId);
    if (session.expirationTimer) clearTimeout(session.expirationTimer);
    session.expirationTimer = undefined;
    const release = () => {
      if (session.handle && !session.released) {
        session.released = true;
        void window.electron?.fileDrag?.release(session.handle);
      }
    };
    if (session.starting) void session.starting.then(release, release);
    else release();
  };

  useEffect(
    () => () => {
      for (const [fileId, session] of nativeFileDragSessionsRef.current) {
        session.cancelled = true;
        if (session.expirationTimer) clearTimeout(session.expirationTimer);
        if (session.handle && !session.released) {
          session.released = true;
          const handle = session.handle;
          if (session.starting) {
            void session.starting.then(
              () => window.electron?.fileDrag?.release(handle),
              () => window.electron?.fileDrag?.release(handle),
            );
          } else void window.electron?.fileDrag?.release(session.handle);
        }
        nativeFileDragSessionsRef.current.delete(fileId);
      }
    },
    [],
  );

  const exportFile = async (
    file: LibraryFile,
    format: "original" | "txt" | "md" | "pdf" | "docx" | "pptx" | "xlsx",
  ) => {
    if (!conversationId) return;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/files/${file.id}/export?format=${format}`,
      { timeoutMs: 120_000 },
    )) as Response;
    const extension = format === "original" ? file.name.split(".").pop() || "bin" : format;
    await downloadBlobResponse(response, `${file.name.replace(/\.[^.]+$/, "")}.${extension}`);
  };

  const exportSelectedFiles = async () => {
    if (!conversationId || selectedFileIds.size === 0) return;
    const chosen = files.filter((file) => selectedFileIds.has(file.id));
    if (chosen.length === 1) {
      await downloadFile(chosen[0]);
      return;
    }
    setActionError(null);
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/files/export`, {
      method: "POST",
      body: JSON.stringify({ file_ids: chosen.map((file) => file.id) }),
      timeoutMs: 120_000,
    })) as Response;
    const downloaded = await downloadBlobResponse(response, "deepspace-library-export.zip");
    if (downloaded) setSelectedFileIds(new Set());
  };

  const startRename = (file: LibraryFile) => {
    setActionError(null);
    setRenamingId(file.id);
    setRenameValue(file.name);
  };

  const renameFile = async (file: LibraryFile) => {
    const name = renameValue.trim();
    if (!conversationId || !name) return;
    if (!name.includes(".")) {
      setActionError("Include a file extension, for example notes.md.");
      return;
    }

    setSaving(true);
    setActionError(null);
    try {
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/files/${file.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({ name }),
        },
      )) as Response;
      if (!response.ok) {
        setActionError("That name could not be saved. Choose a different valid filename.");
        return;
      }
      const renamed = (await response.json()) as LibraryFile;
      setSelected((current) => (current?.id === renamed.id ? { ...current, ...renamed } : current));
      setRenamingId(null);
      await refresh();
    } finally {
      setSaving(false);
    }
  };

  const deleteFile = async (file: LibraryFile): Promise<boolean> => {
    if (!conversationId) return false;

    setDeletingId(file.id);
    setActionError(null);
    try {
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/files/${file.id}`,
        { method: "DELETE" },
      )) as Response;
      if (!response.ok) {
        setActionError("The file could not be deleted. Please try again.");
        return false;
      }
      if (selected?.id === file.id) {
        setSelected(null);
        setDraft("");
      }
      await refresh();
      return true;
    } finally {
      setDeletingId(null);
    }
  };

  const updateUploadItem = useCallback((id: string, update: Partial<UploadItem>) => {
    setUploadItems((items) =>
      items.map((item) => (item.id === id ? { ...item, ...update } : item)),
    );
  }, []);

  const readUpload = async (uploadId: string): Promise<LibraryUpload | null> => {
    if (!conversationId) return null;
    const response = (await fetchWithAuth(
      `/deepspace/library/${conversationId}/uploads/${uploadId}`,
      { timeoutMs: 8_000 },
    )) as Response;
    return response.ok ? ((await response.json()) as LibraryUpload) : null;
  };

  const runUploadSession = async (session: LibraryUpload, file: File, itemId: string) => {
    if (!conversationId || activeUploadIdsRef.current.has(session.id)) return;
    activeUploadIdsRef.current.add(session.id);
    const controller = new AbortController();
    let lastProgressPaintAt = 0;
    uploadControllersRef.current[session.id] = controller;
    try {
      let current = session;
      updateUploadItem(itemId, {
        uploadId: session.id,
        status: "uploading",
        loaded: current.bytes_received,
      });
      for (let index = 0; index < current.total_chunks; index += 1) {
        if (controller.signal.aborted) throw new DOMException("Upload cancelled", "AbortError");
        if (current.received_chunks.includes(index)) continue;
        const chunk = file.slice(
          index * current.chunk_size,
          Math.min(file.size, (index + 1) * current.chunk_size),
        );
        const baseLoaded = current.bytes_received;
        const response = await uploadWithAuthProgress(
          `/deepspace/library/${conversationId}/uploads/${current.id}/chunks/${index}`,
          chunk,
          {
            method: "PUT",
            signal: controller.signal,
            timeoutMs: 120_000,
            onProgress: (loaded) => {
              // Browser upload events can fire many times per second.  Throttle
              // state updates so large files never monopolize React rendering.
              const now = performance.now();
              if (now - lastProgressPaintAt < 80 && loaded < chunk.size) return;
              lastProgressPaintAt = now;
              updateUploadItem(itemId, { loaded: Math.min(file.size, baseLoaded + loaded) });
            },
          },
        );
        if (!response.ok) throw new Error("The upload chunk was rejected by the server.");
        current = (await response.json()) as LibraryUpload;
        updateUploadItem(itemId, { loaded: current.bytes_received });
      }
      const completeResponse = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/uploads/${current.id}/complete`,
        { method: "POST", timeoutMs: 15_000 },
      )) as Response;
      if (!completeResponse.ok) throw new Error("The upload could not be queued for processing.");
      current = (await completeResponse.json()) as LibraryUpload;
      updateUploadItem(itemId, { status: "processing", loaded: file.size });
      for (let attempt = 0; attempt < 180; attempt += 1) {
        if (controller.signal.aborted) throw new DOMException("Upload cancelled", "AbortError");
        if (current.status === "completed") {
          updateUploadItem(itemId, { status: "complete", loaded: file.size });
          await deletePersistedUpload(current.id);
          await refresh();
          return;
        }
        if (current.status === "failed" || current.status === "cancelled") {
          throw new Error(current.error ?? "The file could not be imported.");
        }
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        const next = await readUpload(current.id);
        if (!next) throw new Error("The upload session could not be found.");
        current = next;
        updateUploadItem(itemId, {
          status:
            current.status === "processing" || current.status === "queued"
              ? "processing"
              : "uploading",
          loaded: current.bytes_received,
        });
      }
      throw new Error("The file is taking longer than expected. It will resume automatically.");
    } catch (error) {
      if (controller.signal.aborted) {
        updateUploadItem(itemId, { status: "cancelled", error: "Cancelled" });
      } else {
        const message = error instanceof Error ? error.message : "The file could not be imported.";
        updateUploadItem(itemId, { status: "error", error: message });
      }
    } finally {
      activeUploadIdsRef.current.delete(session.id);
      delete uploadControllersRef.current[session.id];
      setImporting((value) => value && Object.keys(uploadControllersRef.current).length > 0);
    }
  };

  const createUploadSession = async (file: File): Promise<LibraryUpload> => {
    if (!conversationId) throw new Error("No DeepSpace conversation is active.");
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
      method: "POST",
      body: JSON.stringify({
        name: file.name,
        size_bytes: file.size,
        content_type: file.type || "application/octet-stream",
        parent_folder_id: currentFolderId,
      }),
      timeoutMs: 15_000,
    })) as Response;
    if (!response.ok) throw new Error("The upload session could not be created.");
    return (await response.json()) as LibraryUpload;
  };

  async function resumeUploads() {
    if (!conversationId) return;
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
      timeoutMs: 8_000,
    })) as Response;
    if (!response.ok) return;
    const sessions = (await response.json()) as LibraryUpload[];
    for (const session of sessions) {
      if (activeUploadIdsRef.current.has(session.id)) continue;
      if (session.status === "failed") {
        setUploadItems((items) =>
          items.some((item) => item.uploadId === session.id)
            ? items
            : [
                ...items,
                {
                  id: `resume-${session.id}`,
                  uploadId: session.id,
                  name: session.name,
                  size: session.expected_size,
                  loaded: session.bytes_received,
                  status: "error",
                  error: session.error ?? "The file import failed.",
                },
              ],
        );
        continue;
      }
      const persisted = await getPersistedUpload(session.id);
      if (!persisted) {
        setUploadItems((items) =>
          items.some((item) => item.uploadId === session.id)
            ? items
            : [
                ...items,
                {
                  id: `resume-${session.id}`,
                  uploadId: session.id,
                  name: session.name,
                  size: session.expected_size,
                  loaded: session.bytes_received,
                  status: "error",
                  error: "Select this file again to resume.",
                },
              ],
        );
        continue;
      }
      const itemId = `resume-${session.id}`;
      setUploadItems((items) =>
        items.some((item) => item.uploadId === session.id)
          ? items
          : [
              ...items,
              {
                id: itemId,
                uploadId: session.id,
                name: session.name,
                size: session.expected_size,
                loaded: session.bytes_received,
                status: "queued",
              },
            ],
      );
      void runUploadSession(session, persisted.file, itemId);
    }
  }

  useEffect(() => {
    resumeUploadsRef.current = resumeUploads;
    return () => {
      resumeUploadsRef.current = null;
    };
  });

  const importFiles = async (input: File[] | FileList) => {
    if (!conversationId) return;
    const maxBytes = 25 * 1024 * 1024;
    const filesToUpload = Array.from(input).filter((file) => file.size <= maxBytes);
    const oversized = Array.from(input).filter((file) => file.size > maxBytes);
    if (oversized.length)
      setActionError(`${oversized.length} file(s) exceeded the 25 MB secure upload limit.`);
    if (!filesToUpload.length) return;
    setImporting(true);
    setActionError(null);
    const sessions = await Promise.all(
      filesToUpload.map(async (file, index) => {
        try {
          const session = await createUploadSession(file);
          await savePersistedUpload({ uploadId: session.id, conversationId, file });
          const item = {
            id: `${Date.now()}-${index}-${file.name}`,
            uploadId: session.id,
            name: file.name,
            size: file.size,
            loaded: 0,
            status: "queued" as const,
          };
          setUploadItems((items) => [...items, item]);
          return { session, file, itemId: item.id };
        } catch (error) {
          setActionError(
            error instanceof Error ? error.message : "The upload session could not be created.",
          );
          return null;
        }
      }),
    );
    let next = 0;
    // Large browser uploads are intentionally serialized.  Small batches keep
    // their existing parallelism, while a 9–25 MiB data file cannot compete
    // with other tabs for memory, network buffers, or progress re-renders.
    const hasLargeFile = filesToUpload.some((file) => file.size > 2 * 1024 * 1024);
    const workers = Array.from(
      { length: Math.min(hasLargeFile ? 1 : 3, sessions.filter(Boolean).length) },
      async () => {
        while (next < sessions.length) {
          const index = next;
          next += 1;
          const item = sessions[index];
          if (item) await runUploadSession(item.session, item.file, item.itemId);
        }
      },
    );
    await Promise.all(workers);
    setImporting(false);
  };

  const cancelUpload = useCallback(
    async (item: UploadItem) => {
      if (!conversationId || !item.uploadId) return;
      uploadControllersRef.current[item.uploadId]?.abort();
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/uploads/${item.uploadId}/cancel`,
        { method: "POST", timeoutMs: 15_000 },
      )) as Response;
      if (response.ok) {
        await deletePersistedUpload(item.uploadId);
        updateUploadItem(item.id, { status: "cancelled", error: "Cancelled" });
      }
    },
    [conversationId, updateUploadItem],
  );

  useEffect(() => {
    cancelUploadRef.current = cancelUpload;
    return () => {
      cancelUploadRef.current = null;
    };
  }, [cancelUpload]);

  const handleClipboardPaste = (event: React.ClipboardEvent) => {
    const files = Array.from(event.clipboardData.files);
    if (!files.length) return;
    event.preventDefault();
    void importFiles(files);
  };

  useEffect(() => {
    if (!open) return;
    const handleWindowPaste = (event: ClipboardEvent) => {
      const files = Array.from(event.clipboardData?.files ?? []);
      if (!files.length) return;
      event.preventDefault();
      void importFiles(files);
    };
    window.addEventListener("paste", handleWindowPaste);
    return () => window.removeEventListener("paste", handleWindowPaste);
  }, [open, conversationId, currentFolderId]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectedLabel = useMemo(
    () => (embedded ? "DeepSpace Library" : (selected?.name ?? "DeepSpace Library")),
    [embedded, selected],
  );
  return {
    actionError,
    archiveSelection,
    cancelUploadRef,
    clipboardFile,
    clipboardMode,
    createFile,
    createFolder,
    currentFolderId,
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
    files,
    filesPanelRef,
    filesPanelWidth,
    finishNativeFileDrag,
    folderRenameValue,
    folderStack,
    folders,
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
    setCurrentFolderId,
    setDeleteFolderTarget,
    setDeleteTarget,
    setDraft,
    setDragActive,
    setDraggedEntry,
    setDrawerWidth,
    setDropTargetFolderId,
    setFiles,
    setFilesPanelWidth,
    setFolderRenameValue,
    setFolderStack,
    setFolders,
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
  };
}
