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

export type LibraryFile = {
  id: string;
  name: string;
  content_type: string;
  source: string;
  size_bytes: number;
  content?: string | null;
  parent_folder_id?: string | null;
  version?: number;
  is_binary?: boolean;
  extracted_text?: string | null;
  content_truncated?: boolean;
  download_url?: string | null;
  archive_entries?:
    | { name: string; directory: boolean; compressedSize: number; size: number }[]
    | null;
};

export type LibraryFolder = { id: string; name: string; parent_folder_id?: string | null };
export type ArchiveSelection = { name: string; contentType: string };
export type UploadItem = {
  id: string;
  uploadId?: string;
  name: string;
  size: number;
  loaded: number;
  status: "queued" | "uploading" | "processing" | "complete" | "cancelled" | "error";
  error?: string;
};

export type LibraryUpload = {
  id: string;
  name: string;
  content_type: string;
  expected_size: number;
  chunk_size: number;
  total_chunks: number;
  received_chunks: number[];
  bytes_received: number;
  progress_percent: number;
  status: "pending" | "uploading" | "queued" | "processing" | "completed" | "failed" | "cancelled";
  file_id?: string | null;
  error?: string | null;
};

export type DeepSpaceLibraryDrawerProps = {
  open: boolean;
  embedded?: boolean;
  conversationId: string | null;
  onClose: () => void;
  onVisualArtifactChange?: (block: StructuredBlock) => void | Promise<void>;
};

// Version the preference so older builds cannot restore the Files panel as a
// thin 44px strip after the layout has changed. Collapsing remains available
// through the panel control, but the safe default is always the full panel.
export const LIBRARY_FILES_COLLAPSED_KEY = "deepspace.library.files.collapsed.v2";
export const MAX_BINARY_BROWSER_PREVIEW_BYTES = 5 * 1024 * 1024;
export const MAX_LIBRARY_EDITABLE_BYTES = 512 * 1024;
export type NativeFileDragSession = {
  cancelled: boolean;
  handle?: string;
  expirationTimer?: ReturnType<typeof setTimeout>;
  released: boolean;
  preparing?: Promise<void>;
  starting?: Promise<boolean>;
};

export function UploadCancelButton({
  item,
  onCancel,
}: {
  item: UploadItem;
  onCancel: (item: UploadItem) => Promise<void>;
}) {
  return (
    <button
      type="button"
      onClick={() => void onCancel(item)}
      className="text-foreground/50 hover:text-rose-300"
      title="Cancel upload"
    >
      <X size={12} />
    </button>
  );
}
