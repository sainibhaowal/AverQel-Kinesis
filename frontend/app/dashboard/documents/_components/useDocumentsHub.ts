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

import {
  Document,
  DocumentStatusUpdate,
  OrganizationChoice,
  PIPELINE_STAGE_ORDER,
  TERMINAL_DOCUMENT_STATUSES,
  textToSafeNoteHtml,
  mergeDocumentStatus,
  RoundedTagFilter,
  SupportedFormat,
  SupportedFormatsResponse,
  DocumentObservability,
  PendingDocumentAction,
} from "./documents-hub-shared";

export function useDocumentsHub() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const savedViewId = searchParams.get("saved_view");
  const smartCollectionId = searchParams.get("smart_collection");
  const [documents, setDocuments] = useState<Document[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [quarantineOnly, setQuarantineOnly] = useState(false);
  const [tagFilter, setTagFilter] = useState("");
  const [hubViewMode, setHubViewMode] = useState<"list" | "graph">("list");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [isSourcesOpen, setIsSourcesOpen] = useState(false);
  const [showFormats, setShowFormats] = useState(false);
  const [supportedFormats, setSupportedFormats] = useState<SupportedFormatsResponse | null>(null);
  const [observability, setObservability] = useState<DocumentObservability | null>(null);
  const [duplicateCount, setDuplicateCount] = useState<number | null>(null);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkTags, setBulkTags] = useState<OrganizationChoice[]>([]);
  const [bulkFolders, setBulkFolders] = useState<OrganizationChoice[]>([]);
  const [activeSavedViewName, setActiveSavedViewName] = useState<string | null>(null);
  const [inspectorTarget, setInspectorTarget] = useState<{ id: string; name: string } | null>(null);
  const [rawViewerTarget, setRawViewerTarget] = useState<{ id: string; name: string } | null>(null);
  const [rawFileUrl, setRawFileUrl] = useState<string | null>(null);
  const [pagePreviewUrl, setPagePreviewUrl] = useState<string | null>(null);
  const [pagePreviewNumber, setPagePreviewNumber] = useState(1);
  const [pagePreviewLoading, setPagePreviewLoading] = useState(false);
  const [rawFileContentType, setRawFileContentType] = useState<string | null>(null);
  const [rawTextContent, setRawTextContent] = useState<string | null>(null);
  const [isRawLoading, setIsRawLoading] = useState(false);
  const [viewerMode, setViewerMode] = useState<"raw" | "text">("raw");
  const [selection, setSelection] = useState<{ text: string; x: number; y: number } | null>(null);
  const [pasteDialogOpen, setPasteDialogOpen] = useState(false);
  const [pasteDraft, setPasteDraft] = useState("");
  const [rawLoadingPhase, setRawLoadingPhase] = useState<"secure" | "text" | "ready">("secure");
  const [mounted, setMounted] = useState(false);
  const [pendingAction, setPendingAction] = useState<PendingDocumentAction | null>(null);
  const [documentActionBusy, setDocumentActionBusy] = useState(false);
  const drawerRef = useRef<HTMLDivElement>(null);
  const { user } = useAuth();
  const uploadOwnerId = user ? `${user.tenant_id}:${user.id}` : null;
  const normalizedRoles = user?.roles.map(normalizeRole) ?? [];
  const canManageDocuments = normalizedRoles.some((role) =>
    ["admin", "editor", "user"].includes(role),
  );

  useEffect(() => {
    queueMicrotask(() => setMounted(true));
  }, []);

  useEffect(() => {
    if (!uploadOwnerId) clearQueryDraftFiles();
  }, [uploadOwnerId]);

  const fetchDocuments = useCallback(
    async (showLoading = true, search = searchQuery) => {
      if (showLoading) setLoading(true);
      try {
        const normalizedSearch = search.trim();
        const query = new URLSearchParams();
        if (normalizedSearch) query.set("q", normalizedSearch);
        if (quarantineOnly) query.set("quarantined", "true");
        if (tagFilter) query.set("tag_id", tagFilter);
        let endpoint = `/documents${query.size ? `?${query}` : ""}`;
        if (smartCollectionId) {
          query.set("smart_collection_id", smartCollectionId);
          query.set("limit", "100");
          endpoint = `/documents?${query}`;
        } else if (savedViewId) {
          endpoint = `/documents/organization/saved-views/${encodeURIComponent(savedViewId)}/documents`;
        }
        let res = (await fetchWithAuth(endpoint)) as Response;
        // The API deliberately returns 503 when its DB pool is temporarily
        // saturated. Recover from that short startup burst automatically rather
        // than making the user refresh the whole page.
        if ([502, 503, 504].includes(res.status)) {
          const retryAfter = Number(res.headers.get("Retry-After"));
          await new Promise((resolve) =>
            window.setTimeout(
              resolve,
              Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter * 1000 : 750,
            ),
          );
          res = (await fetchWithAuth(endpoint)) as Response;
        }
        if (res.ok) {
          const data = await res.json();
          if (savedViewId) {
            setActiveSavedViewName(typeof data.name === "string" ? data.name : "Saved view");
            setDocuments(
              (data.items ?? []).map((item: Record<string, unknown>) => ({
                document_id: String(item.document_id),
                filename: String(item.filename ?? "Unnamed document"),
                content_type: String(item.content_type ?? "application/octet-stream"),
                size_bytes: Number(item.size_bytes ?? 0),
                status: String(item.status ?? "unknown"),
                processing_progress: Number(item.processing_progress ?? 0),
                quarantined: Boolean(item.quarantined),
                information_yield: null,
                created_at: String(item.created_at ?? ""),
              })),
            );
          } else {
            setActiveSavedViewName(null);
            setDocuments(data.items);
          }
          setError(null);
        } else {
          setDocuments([]);
          setError(
            res.status === 401
              ? "Session expired. Redirecting to login..."
              : "Failed to load documents.",
          );
        }
      } catch (error) {
        console.error("Failed to fetch documents", error);
        setDocuments([]);
        setError("Failed to load documents.");
      } finally {
        if (showLoading) setLoading(false);
      }
    },
    [quarantineOnly, savedViewId, searchQuery, smartCollectionId, tagFilter],
  );

  useEffect(() => {
    // The first load must clear the initial loading state after the API
    // response. Background refreshes continue to use showLoading=false.
    const timer = window.setTimeout(() => void fetchDocuments(true, searchQuery), 250);
    return () => window.clearTimeout(timer);
  }, [fetchDocuments, searchQuery]);

  useEffect(() => {
    let cancelled = false;
    const fetchOperations = async () => {
      try {
        const [opsRes, duplicatesRes, tagsRes, foldersRes] = (await Promise.all([
          fetchWithAuth("/documents/ops/observability"),
          fetchWithAuth("/documents/duplicates"),
          fetchWithAuth("/documents/organization/tags"),
          fetchWithAuth("/documents/organization/folders"),
        ])) as [Response, Response, Response, Response];
        if (!cancelled && opsRes.ok)
          setObservability((await opsRes.json()) as DocumentObservability);
        if (!cancelled && duplicatesRes.ok) {
          const data = (await duplicatesRes.json()) as { total_duplicate_documents?: number };
          setDuplicateCount(data.total_duplicate_documents ?? 0);
        }
        if (!cancelled && tagsRes.ok) {
          const data = (await tagsRes.json()) as { items?: OrganizationChoice[] };
          setBulkTags(data.items ?? []);
        }
        if (!cancelled && foldersRes.ok) {
          const data = (await foldersRes.json()) as { items?: OrganizationChoice[] };
          setBulkFolders(data.items ?? []);
        }
      } catch (error) {
        console.error("Failed to fetch document operations", error);
      }
    };
    void fetchOperations();
    const timer = window.setInterval(() => void fetchOperations(), 15000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  useRealtimeEvents(() => {
    void fetchDocuments(false);
  }, ["documents"]);

  // Real-time updates via SSE
  useEffect(() => {
    // The isolated browser harness supplies deterministic document fixtures and
    // deliberately has no realtime service. Keep the optional SSE transport
    // out of that run so expected isolation does not become console noise.
    if (process.env.NEXT_PUBLIC_E2E_DISABLE_REALTIME === "1") return;
    let cancelled = false;
    let eventSource: EventSource | null = null;

    const connect = async () => {
      try {
        const ticketResponse = (await fetchWithAuth("/documents/events/ticket")) as Response;
        if (!ticketResponse.ok || cancelled) return;
        const payload = (await ticketResponse.json()) as { ticket?: string };
        if (!payload.ticket || cancelled) return;

        const streamUrl = `${getApiBaseUrl().replace(/\/+$/, "")}/documents/events/stream?ticket=${encodeURIComponent(payload.ticket)}`;
        eventSource = new EventSource(streamUrl);
        eventSource.onmessage = (event) => {
          try {
            const update = JSON.parse(event.data) as DocumentStatusUpdate;
            setDocuments((prev) =>
              prev.map((doc) =>
                doc.document_id === update.document_id ? mergeDocumentStatus(doc, update) : doc,
              ),
            );
          } catch (err) {
            console.error("SSE parse error:", err);
          }
        };
        eventSource.onerror = (err) => {
          console.error("SSE connection error:", err);
          eventSource?.close();
        };
      } catch (err) {
        if (!cancelled) console.error("Failed to establish document event stream:", err);
      }
    };

    void connect();
    return () => {
      cancelled = true;
      eventSource?.close();
    };
  }, []);

  useEffect(() => {
    const fetchSupportedFormats = async () => {
      try {
        const response = (await fetchWithAuth("/documents/supported-formats")) as Response;
        if (!response.ok) return;
        const data = (await response.json()) as SupportedFormatsResponse;
        setSupportedFormats(data);
      } catch (error) {
        console.error("Failed to load supported format list", error);
      }
    };
    fetchSupportedFormats();
  }, []);

  const openRawViewer = async (id: string, name: string) => {
    if (rawFileUrl) URL.revokeObjectURL(rawFileUrl);
    if (pagePreviewUrl) URL.revokeObjectURL(pagePreviewUrl);
    setRawViewerTarget({ id, name });
    setIsRawLoading(true);
    setRawTextContent(null);
    setRawFileUrl(null);
    setPagePreviewUrl(null);
    setPagePreviewNumber(1);
    setRawFileContentType(null);
    setRawLoadingPhase("secure");
    setViewerMode("raw"); // Default to the original source file
    try {
      // Fetch both for seamless switching
      let sourceContentType = "";
      const [downloadRes, fullTextRes] = await Promise.all([
        fetchWithAuth(`/documents/${id}/download`),
        fetchWithAuth(`/documents/${id}/full-text`),
      ]);

      if (downloadRes.ok) {
        const contentType = downloadRes.headers.get("content-type") || "";
        sourceContentType = contentType;
        if (contentType) {
          const blob = await (downloadRes as Response).blob();
          setRawFileUrl(URL.createObjectURL(blob));
          setRawFileContentType(contentType);
        }
      }

      // Use the authenticated server renderer for PDF and LibreOffice-backed
      // formats in the eye drawer. This keeps the original private and makes
      // the outside preview match the document detail page.
      if (libraryFileSupportsServerPagePreview(name, sourceContentType)) {
        const pageResponse = (await fetchWithAuth(`/documents/${id}/pages/1`)) as Response;
        if (pageResponse.ok && pageResponse.headers.get("content-type")?.startsWith("image/")) {
          const pageBlob = await pageResponse.blob();
          setPagePreviewUrl(URL.createObjectURL(pageBlob));
        }
      }

      setRawLoadingPhase("text");
      if (fullTextRes.ok) {
        const data = await (fullTextRes as Response).json();
        const extractedContent = typeof data.content === "string" ? data.content : "";
        setRawTextContent(extractedContent);
        const kind = libraryFileKind(name, sourceContentType);
        // PDFs/images keep their native browser surface. CSV, Office,
        // Markdown, JSON, and source files open in the format-aware renderer
        // instead of showing a download-only fallback.
        if (
          !downloadRes.ok ||
          (extractedContent.trim() && !["pdf", "image", "svg", "video", "audio"].includes(kind))
        ) {
          setViewerMode("text");
        }
      }
    } catch (err) {
      console.error("Error loading raw document", err);
    } finally {
      setRawLoadingPhase("ready");
      setIsRawLoading(false);
    }
  };

  const loadPagePreview = async (page: number) => {
    if (!rawViewerTarget || page < 1) return;
    setPagePreviewLoading(true);
    try {
      const response = (await fetchWithAuth(
        `/documents/${rawViewerTarget.id}/pages/${page}`,
      )) as Response;
      if (!response.ok || !response.headers.get("content-type")?.startsWith("image/")) return;
      const nextUrl = URL.createObjectURL(await response.blob());
      if (pagePreviewUrl) URL.revokeObjectURL(pagePreviewUrl);
      setPagePreviewUrl(nextUrl);
      setPagePreviewNumber(page);
    } finally {
      setPagePreviewLoading(false);
    }
  };

  const saveToNotes = async (mode: "full" | "selection" = "full", customText?: string) => {
    if (!rawViewerTarget) return;
    setIsRawLoading(true);
    try {
      let finalContent = "";
      let titlePrefix = "Research";

      const selectedText = customText?.trim() || selection?.text?.trim();
      if (selectedText) {
        finalContent = textToSafeNoteHtml(selectedText);
        titlePrefix = "Highlight";
      } else if (mode === "selection") {
        try {
          const text = await navigator.clipboard.readText();
          if (!text) throw new Error("Clipboard empty");
          finalContent = textToSafeNoteHtml(text);
          titlePrefix = "Insight";
        } catch {
          setPasteDialogOpen(true);
          setIsRawLoading(false);
          return;
        }
      } else {
        // Use pre-fetched text if available
        if (rawTextContent) {
          finalContent = textToSafeNoteHtml(rawTextContent);
        } else {
          const res = await fetchWithAuth(`/documents/${rawViewerTarget.id}/full-text`);
          if (!res.ok) throw new Error("Failed to fetch source text");
          const data = await (res as Response).json();
          finalContent = textToSafeNoteHtml(data.content);
        }
      }

      await saveDocumentContentToDeepSpace({
        title: `${titlePrefix}: ${rawViewerTarget.name}`,
        contentHtml: finalContent,
      });
      setSelection(null);
      setPasteDialogOpen(false);
      setPasteDraft("");
      toast.success("Content added to your active DeepSpace note.");
    } catch (err) {
      console.error("Failed to save note", err);
      toast.error(err instanceof Error ? err.message : "Unable to send content to notes.");
    } finally {
      setIsRawLoading(false);
    }
  };

  const handlePasteSelection = async () => {
    if (selection?.text) {
      await saveToNotes("selection", selection.text);
      return;
    }
    await saveToNotes("selection");
  };

  const handleTextSelection = () => {
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) {
      setSelection(null);
      return;
    }

    const text = sel.toString().trim();
    if (!text || text.length < 3) {
      setSelection(null);
      return;
    }

    const range = sel.getRangeAt(0);
    const rect = range.getBoundingClientRect();

    setSelection({
      text,
      x: rect.left + rect.width / 2,
      y: rect.top - 12,
    });
  };

  const closeRawViewer = () => {
    if (rawFileUrl) URL.revokeObjectURL(rawFileUrl);
    if (pagePreviewUrl) URL.revokeObjectURL(pagePreviewUrl);
    setRawViewerTarget(null);
    setRawFileUrl(null);
    setPagePreviewUrl(null);
    setRawFileContentType(null);
    setPasteDialogOpen(false);
    setPasteDraft("");
  };

  const downloadRawFile = () => {
    if (!rawFileUrl || !rawViewerTarget) return;
    const anchor = document.createElement("a");
    anchor.href = rawFileUrl;
    anchor.download = rawViewerTarget.name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  };

  const deleteDocument = (id: string, filename: string) => {
    setPendingAction({ type: "delete", id, filename });
  };

  const reingestDocument = (id: string, filename: string) => {
    setPendingAction({ type: "reingest", id, filename });
  };

  const executeDocumentAction = async () => {
    if (!pendingAction) return;
    const action = pendingAction;
    setDocumentActionBusy(true);
    try {
      if (action.type === "delete") {
        const res = (await fetchWithAuth(`/documents/${action.id}`, {
          method: "DELETE",
        })) as Response;
        if (res.ok) {
          setDocuments((prev) => prev.filter((d) => d.document_id !== action.id));
          toast.success(`"${action.filename}" deleted.`);
        } else {
          toast.error(await readApiErrorMessage(res, "Failed to delete document."));
        }
      } else {
        const res = (await fetchWithAuth(`/documents/${action.id}/reingest`, {
          method: "POST",
        })) as Response;
        if (res.ok) {
          await fetchDocuments(false);
          toast.success(`"${action.filename}" queued for re-ingestion.`);
        } else {
          toast.error(await readApiErrorMessage(res, "Failed to re-ingest document."));
        }
      }
    } catch (err) {
      console.error(err);
      toast.error(err instanceof Error ? err.message : "The document action failed.");
    } finally {
      setDocumentActionBusy(false);
      setPendingAction(null);
    }
  };

  useHotkeys([
    {
      combo: { key: "u", ctrlOrCmd: true },
      handler: (e) => {
        e.preventDefault();
        setIsUploadOpen(true);
      },
    },
  ]);

  const formatBytes = (bytes: number) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  };

  const toggleDocumentSelection = (documentId: string) => {
    setSelectedDocumentIds((current) => {
      const next = new Set(current);
      if (next.has(documentId)) next.delete(documentId);
      else next.add(documentId);
      return next;
    });
  };

  const runBulkOperation = async (
    operation: "retry" | "resume" | "reprocess" | "export" | "tag" | "untag" | "move",
    extra?: { tag_id?: string; tag_ids?: string[]; folder_id?: string },
  ) => {
    const documentIds = [...selectedDocumentIds];
    if (!documentIds.length) return;
    setBulkBusy(true);
    try {
      const response = (await fetchWithAuth(`/documents/bulk/${operation}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: documentIds, ...extra }),
      })) as Response;
      if (!response.ok)
        throw new Error(await readApiErrorMessage(response, "Bulk operation failed."));
      if (operation === "export") {
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = "documents-export.zip";
        anchor.click();
        URL.revokeObjectURL(url);
      } else {
        const result = (await response.json()) as { accepted_ids?: string[] };
        toast.success(`${result.accepted_ids?.length ?? 0} document(s) queued.`);
        await fetchDocuments(false);
      }
      setSelectedDocumentIds(new Set());
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Bulk operation failed.");
    } finally {
      setBulkBusy(false);
    }
  };

  const runBulkMetadataOperation = async (operation: "tag" | "untag" | "move") => {
    const choices = operation === "tag" || operation === "untag" ? bulkTags : bulkFolders;
    const label = operation === "tag" || operation === "untag" ? "tag" : "folder";
    if (!choices.length) {
      toast.error(`Create a ${label} before using this action.`);
      return;
    }
    const options = choices.map((choice) => `${choice.name} (${choice.id})`).join("\n");
    const value = await averqelPrompt(
      `Enter one or more ${label} names or IDs, separated by commas:\n\n${options}`,
    );
    const requested = (value ?? "")
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean);
    if (!requested.length) return;
    const selectedIds = requested
      .map(
        (entry) =>
          choices.find(
            (choice) => choice.id === entry || choice.name.toLowerCase() === entry.toLowerCase(),
          )?.id,
      )
      .filter((id): id is string => Boolean(id));
    if (selectedIds.length !== requested.length) {
      toast.error(`One or more ${label}s were not found in this workspace.`);
      return;
    }
    await runBulkOperation(
      operation,
      operation === "move" ? { folder_id: selectedIds[0] } : { tag_ids: [...new Set(selectedIds)] },
    );
  };

  const statusColors: Record<string, string> = {
    queued: "!text-primary !bg-primary/5 !border-primary/20",
    downloading: "!text-warning !bg-warning/5 !border-warning/20",
    parsing: "!text-accent !bg-accent/5 !border-accent/20",
    chunking: "!text-primary !bg-primary/10 !border-primary/20",
    embedding: "!text-primary !bg-primary/15 !border-primary/30",
    completed: "!text-emerald-500 !bg-emerald-500/5 !border-emerald-500/20",
    indexed: "!text-emerald-500 !bg-emerald-500/5 !border-emerald-500/20",
    failed: "!text-danger !bg-danger/5 !border-danger/20",
    dead_lettered: "!text-foreground/40 !bg-foreground/5 !border-foreground/10",
  };
  return {
    activeSavedViewName,
    bulkBusy,
    bulkTags,
    canManageDocuments,
    closeRawViewer,
    deleteDocument,
    documentActionBusy,
    documents,
    downloadRawFile,
    drawerRef,
    duplicateCount,
    error,
    executeDocumentAction,
    fetchDocuments,
    formatBytes,
    handlePasteSelection,
    handleTextSelection,
    hubViewMode,
    inspectorTarget,
    isRawLoading,
    isSourcesOpen,
    isUploadOpen,
    loadPagePreview,
    loading,
    mounted,
    observability,
    openRawViewer,
    pagePreviewLoading,
    pagePreviewNumber,
    pagePreviewUrl,
    pasteDialogOpen,
    pasteDraft,
    pendingAction,
    quarantineOnly,
    rawFileContentType,
    rawFileUrl,
    rawLoadingPhase,
    rawTextContent,
    rawViewerTarget,
    reingestDocument,
    router,
    runBulkMetadataOperation,
    runBulkOperation,
    saveToNotes,
    savedViewId,
    searchQuery,
    selectedDocumentIds,
    selection,
    setDocuments,
    setHubViewMode,
    setInspectorTarget,
    setIsSourcesOpen,
    setIsUploadOpen,
    setPasteDialogOpen,
    setPasteDraft,
    setPendingAction,
    setQuarantineOnly,
    setSearchQuery,
    setSelectedDocumentIds,
    setShowFormats,
    setTagFilter,
    setViewerMode,
    showFormats,
    smartCollectionId,
    statusColors,
    supportedFormats,
    tagFilter,
    toggleDocumentSelection,
    uploadOwnerId,
    viewerMode,
  };
}
