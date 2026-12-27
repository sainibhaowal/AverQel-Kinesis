"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { motion, AnimatePresence } from "framer-motion";
import {
  FolderOpen,
  Plus,
  FileText,
  RefreshCcw,
  ListChecks,
  X,
  Trash2,
  Database,
  Upload,
  Eye,
  Search,
  Activity,
  CheckSquare,
  Square,
  Download,
  ChevronDown,
  List,
  Network,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { fetchWithAuth, getApiBaseUrl } from "@/lib/api";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import UploadModal from "@/app/components/dashboard/documents/UploadModal";
import BuiltInSourcesModal from "@/app/components/dashboard/documents/BuiltInSourcesModal";
import DocumentInspector from "@/app/components/dashboard/documents/DocumentInspector";
import DashboardSectionHeader from "@/app/components/ui/navigation/DashboardSectionHeader";
import ConfirmationModal from "@/app/components/ui/overlays/ConfirmationModal";
import EmptyState from "@/app/components/ui/feedback/EmptyState";
import { useHotkeys } from "@/app/hooks/useHotkeys";
import { readApiErrorMessage } from "@/lib/api/documents";
import { saveDocumentContentToDeepSpace } from "@/lib/storage/deepspace-document-notes";
import toast from "react-hot-toast";
import { useAuth } from "@/app/context/AuthContext";
import { normalizeRole } from "@/lib/auth/roles";
import DocumentOrganizationPanel from "../DocumentOrganizationPanel";
import { averqelPrompt } from "@/app/components/ui/overlays/AverQelDialogHost";
import { LibraryPreview } from "../../deepspace/_components/library/DeepSpaceLibraryPreview";
import {
  libraryFileKind,
  libraryFileSupportsServerPagePreview,
} from "../../deepspace/_components/library/DeepSpaceLibraryFormats";
import { clearQueryDraftFiles } from "../../query/_lib/query-uploads";
import QueryUploadActivity from "../_components/QueryUploadActivity";
import KnowledgeGraphViewer, {
  type KnowledgeGraphEdge,
  type KnowledgeGraphNode,
} from "@/app/components/ui/data-display/KnowledgeGraphViewer";

export interface Document {
  document_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: string;
  processing_progress: number;
  quarantined: boolean;
  information_yield: number | null;
  created_at: string;
  extraction_method?: string | null;
  extraction_coverage_score?: number | null;
  extraction_ocr_used?: boolean;
  extraction_vision_used?: boolean;
  extraction_warnings?: string[];
  updated_at?: string;
  tags?: Array<{ id: string; name: string; color?: string }>;
}

export interface DocumentStatusUpdate {
  document_id: string;
  status: string;
  progress: number;
  updated_at?: string | null;
}

export interface OrganizationChoice {
  id: string;
  name: string;
}

export const PIPELINE_STAGE_ORDER: Record<string, number> = {
  queued: 0,
  downloading: 1,
  parsing: 2,
  chunking: 3,
  embedding: 4,
  completed: 5,
  indexed: 5,
  failed: 5,
  dead_lettered: 5,
};

export const TERMINAL_DOCUMENT_STATUSES = new Set([
  "completed",
  "indexed",
  "failed",
  "dead_lettered",
]);

export function textToSafeNoteHtml(value: string): string {
  const escaped = value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
  return escaped
    .split(/\n{2,}/)
    .map((paragraph) => `<p>${paragraph.replace(/\n/g, "<br/>")}</p>`)
    .join("");
}

export function mergeDocumentStatus(current: Document, incoming: DocumentStatusUpdate): Document {
  const currentTime = current.updated_at ? Date.parse(current.updated_at) : NaN;
  const incomingTime = incoming.updated_at ? Date.parse(incoming.updated_at) : NaN;

  // Redis events can arrive late. Never let an older event move a document
  // backwards after the authoritative API has reported a newer state.
  if (Number.isFinite(currentTime) && Number.isFinite(incomingTime) && incomingTime < currentTime) {
    return current;
  }

  const currentStatus = current.status.toLowerCase();
  const incomingStatus = incoming.status.toLowerCase();
  if (
    !Number.isFinite(currentTime) &&
    !Number.isFinite(incomingTime) &&
    TERMINAL_DOCUMENT_STATUSES.has(currentStatus) &&
    !TERMINAL_DOCUMENT_STATUSES.has(incomingStatus)
  ) {
    return current;
  }

  if (
    incomingStatus !== currentStatus &&
    (PIPELINE_STAGE_ORDER[incomingStatus] ?? 0) < (PIPELINE_STAGE_ORDER[currentStatus] ?? 0)
  ) {
    return current;
  }

  return {
    ...current,
    status: incoming.status,
    processing_progress:
      incomingStatus === currentStatus
        ? Math.max(current.processing_progress, incoming.progress)
        : incoming.progress,
    updated_at: incoming.updated_at ?? current.updated_at,
  };
}

export function RoundedTagFilter({
  value,
  options,
  disabled,
  onChange,
}: {
  value: string;
  options: OrganizationChoice[];
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [menuPosition, setMenuPosition] = useState<{
    top: number;
    left: number;
    width: number;
  } | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const selected = options.find((option) => option.id === value)?.name ?? "All tags";

  useEffect(() => {
    const close = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!rootRef.current?.contains(target) && !menuRef.current?.contains(target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  useEffect(() => {
    if (!open) return;
    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (rect) setMenuPosition({ top: rect.bottom + 4, left: rect.left, width: rect.width });
    };
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open]);

  return (
    <div ref={rootRef} className="relative min-w-44">
      <button
        ref={triggerRef}
        type="button"
        aria-label="Filter documents by tag"
        aria-haspopup="listbox"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((current) => !current)}
        className="theme-input flex h-10 w-full items-center justify-between rounded-xl px-3 text-left text-xs font-bold disabled:cursor-not-allowed disabled:opacity-50"
      >
        {selected}
        <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && !disabled && menuPosition && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={menuRef}
              role="listbox"
              style={{
                position: "fixed",
                top: menuPosition.top,
                left: menuPosition.left,
                width: menuPosition.width,
              }}
              className="bg-background border-primary/25 z-[1000] max-h-72 overflow-y-auto overscroll-contain rounded-xl border p-1 shadow-xl"
            >
              <button
                type="button"
                role="option"
                aria-selected={!value}
                onClick={() => {
                  onChange("");
                  setOpen(false);
                }}
                className={`w-full rounded-lg px-3 py-2 text-left text-xs ${!value ? "bg-primary/10 text-primary" : "text-foreground hover:bg-primary/5"}`}
              >
                All tags
              </button>
              {options.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  role="option"
                  aria-selected={option.id === value}
                  onClick={() => {
                    onChange(option.id);
                    setOpen(false);
                  }}
                  className={`w-full rounded-lg px-3 py-2 text-left text-xs ${option.id === value ? "bg-primary/10 text-primary" : "text-foreground hover:bg-primary/5"}`}
                >
                  {option.name}
                </button>
              ))}
            </div>,
            document.body,
          )
        : null}
    </div>
  );
}

export interface SupportedFormat {
  extension: string;
  category: string;
  extraction_method: string;
  needs_conversion: boolean;
}

export interface SupportedFormatsResponse {
  total_formats: number;
  legacy_conversion_enabled: boolean;
  items: SupportedFormat[];
}

export interface DocumentObservability {
  status_counts: Record<string, number>;
  active_ingestion_jobs: number;
  failed_documents: number;
  quarantined_documents: number;
  total_documents: number;
  indexed_documents: number;
  storage_bytes: number;
}

export type PendingDocumentAction = {
  type: "delete" | "reingest";
  id: string;
  filename: string;
};
