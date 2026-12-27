"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  Check,
  ChevronDown,
  Copy,
  Folder,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  KeyRound,
  Save,
  Tag,
  Trash2,
} from "lucide-react";
import { fetchWithAuth } from "@/lib/api";
import { useAuth } from "@/app/context/AuthContext";
import { hasAdminRole, normalizeRole } from "@/lib/auth/roles";
import { averqelConfirm, averqelPrompt } from "@/app/components/ui/overlays/AverQelDialogHost";
import toast from "react-hot-toast";
import SavedViewsPanel from "./SavedViewsPanel";
import ClassificationRulesPanel from "./ClassificationRulesPanel";
import AutomationSchedulesPanel from "./AutomationSchedulesPanel";
import SmartCollectionsPanel from "./SmartCollectionsPanel";
import WebhookGuideSection, { type WebhookUseCaseTemplate } from "./WebhookGuideSection";
import OrganizationGuideCard, {
  DocumentsHubBackButton,
  type GuidePipelineStep,
  type GuideUseCaseTemplate,
} from "./OrganizationGuideCard";

import {
  FOLDER_STEPS,
  FOLDER_TEMPLATES,
  apiPath,
  readApiErrorMessage,
  type Item,
  type DocumentItem,
} from "./organization-shared";

export type ExplorerFolder = { id: string; name: string; parent_id?: string | null };
export type ExplorerDocument = {
  document_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: string;
  quarantined: boolean;
  processing_progress: number;
};

export function FolderExplorer() {
  const [folders, setFolders] = useState<ExplorerFolder[]>([]);
  const [files, setFiles] = useState<ExplorerDocument[]>([]);
  const [selectedFolder, setSelectedFolder] = useState<string | null>(null);
  const [selectedFiles, setSelectedFiles] = useState<Set<string>>(new Set());
  const [folderName, setFolderName] = useState("");
  const [busy, setBusy] = useState(false);

  const loadFolders = async () => {
    const response = (await fetchWithAuth("/documents/organization/folders")) as Response;
    if (response.ok) setFolders(((await response.json()).items ?? []) as ExplorerFolder[]);
  };
  const loadFiles = async (folderId: string | null) => {
    const response = (await fetchWithAuth(
      `/documents/organization/folders/${folderId ?? "unfiled"}/documents`,
    )) as Response;
    if (response.ok) setFiles(((await response.json()).items ?? []) as ExplorerDocument[]);
  };
  const refresh = async () => {
    await Promise.all([loadFolders(), loadFiles(selectedFolder)]);
  };
  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timer);
    // The loader functions are intentionally local to this explorer; the selected folder
    // is the only reactive input that should trigger a refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedFolder]);

  const createFolder = async () => {
    if (!folderName.trim()) return;
    const response = (await fetchWithAuth("/documents/organization/folders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: folderName.trim(), parent_id: selectedFolder }),
    })) as Response;
    if (response.ok) {
      setFolderName("");
      await loadFolders();
      toast.success("Folder created.");
    } else toast.error("Could not create folder.");
  };
  const renameFolder = async (folder: ExplorerFolder) => {
    const name = await averqelPrompt("Folder name", folder.name);
    if (!name?.trim()) return;
    const response = (await fetchWithAuth(`/documents/organization/folders/${folder.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name.trim() }),
    })) as Response;
    if (response.ok) {
      await loadFolders();
      toast.success("Folder renamed.");
    }
  };
  const deleteFolder = async (folder: ExplorerFolder) => {
    if (
      !(await averqelConfirm(`Delete folder ${folder.name}? Files will remain in Documents Hub.`))
    )
      return;
    const response = (await fetchWithAuth(`/documents/organization/folders/${folder.id}`, {
      method: "DELETE",
    })) as Response;
    if (response.ok) {
      if (selectedFolder === folder.id) setSelectedFolder(null);
      await loadFolders();
      toast.success("Folder deleted.");
    }
  };
  const moveFiles = async (documentIds: string[], folderId: string) => {
    const response = (await fetchWithAuth("/documents/bulk/move", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document_ids: documentIds, folder_id: folderId }),
    })) as Response;
    if (response.ok) {
      setSelectedFiles(new Set());
      await loadFiles(selectedFolder);
      toast.success("Files moved.");
    } else toast.error("Could not move files.");
  };
  const uploadFiles = async (fileList: FileList | null, destination = selectedFolder) => {
    if (!fileList?.length) return;
    setBusy(true);
    try {
      for (const file of Array.from(fileList)) {
        const form = new FormData();
        form.append("file", file);
        const upload = (await fetchWithAuth("/documents/upload", {
          method: "POST",
          headers: { "Idempotency-Key": crypto.randomUUID() },
          body: form,
        })) as Response;
        if (!upload.ok) throw new Error(`Could not upload ${file.name}.`);
        const result = (await upload.json()) as { document_id: string };
        if (destination) await moveFiles([result.document_id], destination);
      }
      await loadFiles(destination);
      toast.success("Files uploaded.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };
  const current = folders.find((folder) => folder.id === selectedFolder);
  const renderFolderTree = (parentId: string | null, depth = 0): ReactNode =>
    folders
      .filter((folder) => (folder.parent_id ?? null) === parentId)
      .map((folder) => (
        <div
          key={folder.id}
          onDragOver={(event) => event.preventDefault()}
          onDrop={(event) => {
            event.preventDefault();
            const id = event.dataTransfer.getData("text/document-id");
            if (id) void moveFiles([id], folder.id);
            else if (event.dataTransfer.files.length)
              void uploadFiles(event.dataTransfer.files, folder.id);
          }}
        >
          <button
            type="button"
            onClick={() => setSelectedFolder(folder.id)}
            className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs ${selectedFolder === folder.id ? "bg-primary/10 text-primary font-bold" : "text-muted-foreground hover:bg-foreground/5"}`}
            style={{ paddingLeft: `${12 + depth * 16}px` }}
          >
            <span className="min-w-0 truncate">📁 {folder.name}</span>
            <span className="ml-2 flex shrink-0 gap-1">
              <span
                role="button"
                tabIndex={0}
                aria-label={`Rename ${folder.name}`}
                onClick={(event) => {
                  event.stopPropagation();
                  void renameFolder(folder);
                }}
              >
                ✎
              </span>
              <span
                role="button"
                tabIndex={0}
                aria-label={`Delete ${folder.name}`}
                onClick={(event) => {
                  event.stopPropagation();
                  void deleteFolder(folder);
                }}
              >
                ×
              </span>
            </span>
          </button>
          {renderFolderTree(folder.id, depth + 1)}
        </div>
      ));

  return (
    <main className="documents-theme-scope mx-auto w-full max-w-[1500px] space-y-5 p-4 md:p-8">
      <DocumentsHubBackButton />
      <div className="flex items-center justify-between">
        <div>
          <p className="text-primary text-[10px] font-black tracking-[0.2em] uppercase">
            Documents Hub / Explorer
          </p>
          <h1 className="text-foreground mt-2 text-2xl font-black">Folders</h1>
          <p className="text-muted-foreground mt-1 text-sm">
            Organize, open, upload, and preview files in a native workspace explorer.
          </p>
        </div>
        <label className="bg-primary text-primary-foreground flex cursor-pointer items-center gap-2 rounded-xl px-4 py-3 text-xs font-black uppercase">
          <Plus size={15} /> Add files
          <input
            type="file"
            multiple
            className="hidden"
            onChange={(event) => void uploadFiles(event.target.files)}
          />
        </label>
      </div>
      <div className="theme-panel flex min-h-[560px] overflow-hidden rounded-2xl border">
        <aside
          className="border-glass-border bg-background/30 w-64 shrink-0 border-r p-4"
          onDragOver={(event) => event.preventDefault()}
        >
          <button
            type="button"
            onClick={() => setSelectedFolder(null)}
            className={`mb-2 flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-bold ${selectedFolder === null ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-foreground/5"}`}
          >
            Unfiled files
          </button>
          <div className="space-y-1">{renderFolderTree(null)}</div>
          <div className="border-glass-border mt-4 border-t pt-4">
            <input
              value={folderName}
              onChange={(event) => setFolderName(event.target.value)}
              placeholder={current ? `New folder in ${current.name}` : "New folder"}
              className="theme-input w-full rounded-lg px-3 py-2 text-xs"
            />
            <button
              type="button"
              onClick={() => void createFolder()}
              className="theme-pill mt-2 flex w-full items-center justify-center gap-2 !rounded-xl py-2 text-xs font-bold"
            >
              <Plus size={13} /> Create folder
            </button>
          </div>
        </aside>
        <section
          className="min-w-0 flex-1 p-5"
          onDragOver={(event) => event.preventDefault()}
          onDrop={(event) => {
            event.preventDefault();
            if (event.dataTransfer.files.length) void uploadFiles(event.dataTransfer.files);
          }}
        >
          <div className="border-glass-border text-muted-foreground mb-4 flex items-center gap-2 border-b pb-3 text-xs">
            <button
              type="button"
              onClick={() => setSelectedFolder(null)}
              className="hover:text-primary"
            >
              Documents
            </button>
            {current ? (
              <>
                <span>/</span>
                <span className="text-foreground font-bold">{current.name}</span>
              </>
            ) : null}
          </div>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-foreground text-sm font-black">
                {current?.name ?? "Unfiled files"}
              </h2>
              <p className="text-muted-foreground mt-1 text-xs">
                {files.length} file{files.length === 1 ? "" : "s"}
              </p>
            </div>
            <label className="theme-pill flex cursor-pointer items-center gap-2 px-3 py-2 text-xs font-bold">
              <Plus size={13} /> Add here
              <input
                type="file"
                multiple
                className="hidden"
                onChange={(event) => void uploadFiles(event.target.files)}
              />
            </label>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {files.map((file) => (
              <div
                key={file.document_id}
                draggable
                onDragStart={(event) =>
                  event.dataTransfer.setData("text/document-id", file.document_id)
                }
                className="border-glass-border bg-background/40 flex items-center gap-3 rounded-xl border p-3 text-xs"
              >
                <input
                  type="checkbox"
                  checked={selectedFiles.has(file.document_id)}
                  onChange={() =>
                    setSelectedFiles((currentSet) => {
                      const next = new Set(currentSet);
                      if (next.has(file.document_id)) next.delete(file.document_id);
                      else next.add(file.document_id);
                      return next;
                    })
                  }
                />
                <span className="min-w-0 flex-1 truncate">{file.filename}</span>
                <span className="text-muted-foreground">{file.status}</span>
                <Link
                  href={`/dashboard/documents/${file.document_id}`}
                  className="text-primary font-bold hover:underline"
                >
                  Open
                </Link>
              </div>
            ))}
          </div>
          {selectedFiles.size ? (
            <div className="bg-primary/5 mt-4 flex items-center justify-between rounded-xl p-3 text-xs">
              <span>{selectedFiles.size} selected</span>
              {folders.length > 1 ? (
                <select
                  defaultValue=""
                  onChange={(event) => {
                    if (event.target.value) void moveFiles([...selectedFiles], event.target.value);
                  }}
                  className="theme-input rounded-lg px-3 py-2"
                >
                  <option value="">Move to…</option>
                  {folders
                    .filter((folder) => folder.id !== selectedFolder)
                    .map((folder) => (
                      <option key={folder.id} value={folder.id}>
                        {folder.name}
                      </option>
                    ))}
                </select>
              ) : (
                <span className="text-muted-foreground">Drop files on a folder to move them.</span>
              )}
            </div>
          ) : null}
          {busy ? <p className="text-muted-foreground mt-4 text-xs">Uploading securely…</p> : null}
          {!files.length ? (
            <div className="text-muted-foreground flex min-h-48 items-center justify-center text-sm">
              This folder is empty. Add files or drop a document here.
            </div>
          ) : null}
        </section>
      </div>
      <OrganizationGuideCard
        title="How Folders Work & Use Cases"
        subtitle="Hierarchical folder explorer with drag-and-drop and automated rule routing."
        pipelineTitle="End-to-End Folder Pipeline"
        steps={FOLDER_STEPS}
        templates={FOLDER_TEMPLATES}
        onApplyTemplate={(template) => {
          setFolderName(template.payload.name);
          window.scrollTo({ top: 0, behavior: "smooth" });
          toast.success(`Loaded "${template.title}" folder name. Click Create folder.`);
        }}
      />
    </main>
  );
}
