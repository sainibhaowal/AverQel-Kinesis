"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

// PDF page thumbnails are authenticated blob URLs, so Next Image optimization
// cannot process them. The native image element is intentional here.
/* eslint-disable @next/next/no-img-element */

import { useParams } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  FileText,
  ArrowLeft,
  Database,
  Shield,
  ShieldCheck,
  Clock,
  CheckCircle2,
  AlertCircle,
  Maximize2,
  ChevronRight,
  Search,
  ChevronsDown,
  Sparkles,
  Download,
  RotateCcw,
  GitCompare,
  Brain,
  MessageSquare,
  Link2,
  Pencil,
  Trash2,
  Tag,
  ZoomIn,
  ZoomOut,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { fetchWithAuth } from "@/lib/api";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { saveDocumentContentToDeepSpace } from "@/lib/storage/deepspace-document-notes";
import toast from "react-hot-toast";
import Link from "next/link";
import {
  averqelAlert,
  averqelConfirm,
  averqelPrompt,
} from "@/app/components/ui/overlays/AverQelDialogHost";

import {
  DocumentMetadata,
  VersionHistory,
  VersionsResponse,
  VersionDiffResponse,
  DocumentStatus,
  ChunkPreview,
  ChunksResponse,
  QualityReport,
  ClassificationHistoryItem,
  DocumentComment,
  CHUNK_PAGE_SIZE,
  textToSafeNoteHtml,
  extractMentionIds,
} from "./document-detail-shared";

export function useDocumentDetail() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  const [doc, setDoc] = useState<DocumentMetadata | null>(null);
  const [status, setStatus] = useState<DocumentStatus | null>(null);
  const [versions, setVersions] = useState<VersionHistory[]>([]);
  const [chunks, setChunks] = useState<ChunkPreview[]>([]);
  const [totalChunks, setTotalChunks] = useState(0);
  const [hasMoreChunks, setHasMoreChunks] = useState(false);
  const [loadingMoreChunks, setLoadingMoreChunks] = useState(false);
  const [loading, setLoading] = useState(true);
  const [fullTextLoading, setFullTextLoading] = useState(true);
  const [fullText, setFullText] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"reader" | "technical">("reader");
  const [selection, setSelection] = useState<{ text: string; x: number; y: number } | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [showSecurityVerification, setShowSecurityVerification] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [versionDiff, setVersionDiff] = useState<VersionDiffResponse | null>(null);
  const [restoringVersion, setRestoringVersion] = useState<string | null>(null);
  const [quality, setQuality] = useState<QualityReport | null>(null);
  const [classificationHistory, setClassificationHistory] = useState<ClassificationHistoryItem[]>(
    [],
  );
  const [comments, setComments] = useState<DocumentComment[]>([]);
  const [commentDraft, setCommentDraft] = useState("");
  const [commentBusy, setCommentBusy] = useState(false);
  const [aiAction, setAiAction] = useState<"summarize" | "extract" | "faqs" | "compare">(
    "summarize",
  );
  const [aiAnswer, setAiAnswer] = useState<string | null>(null);
  const [aiCitations, setAiCitations] = useState<Array<Record<string, unknown>>>([]);
  const [aiBusy, setAiBusy] = useState(false);
  const [thumbnailUrls, setThumbnailUrls] = useState<Record<number, string>>({});
  const [shareLink, setShareLink] = useState<{ id: string; token: string } | null>(null);
  const [shareBusy, setShareBusy] = useState(false);
  const [previewPage, setPreviewPage] = useState<number | null>(null);
  const [previewScale, setPreviewScale] = useState(1);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewText, setPreviewText] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const aiActionButtonRef = useRef<HTMLButtonElement>(null);
  const [aiActionMenuOpen, setAiActionMenuOpen] = useState(false);

  const fetchChunks = useCallback(
    async (offset: number, append: boolean) => {
      if (!id) return;
      const response = (await fetchWithAuth(
        `/documents/${id}/chunks?limit=${CHUNK_PAGE_SIZE}&offset=${offset}`,
        { timeoutMs: 60_000, silentTimeout: true },
      )) as Response;
      if (!response.ok) {
        return;
      }
      const data = (await response.json()) as ChunksResponse;
      setTotalChunks(data.total_chunks);
      setHasMoreChunks(data.has_more);
      setChunks((current) => (append ? [...current, ...data.chunks] : data.chunks));
    },
    [id],
  );

  const fetchData = useCallback(async () => {
    if (!id) return;
    try {
      const [metaResult, statusResult] = await Promise.allSettled([
        fetchWithAuth(`/documents/${id}`, { timeoutMs: 60_000, silentTimeout: true }),
        fetchWithAuth(`/documents/${id}/status`, { timeoutMs: 60_000, silentTimeout: true }),
      ]);

      if (metaResult.status === "fulfilled" && metaResult.value.ok)
        setDoc(await metaResult.value.json());
      if (statusResult.status === "fulfilled" && statusResult.value.ok)
        setStatus(await statusResult.value.json());
      await fetchChunks(0, false);

      const [qualityResult, commentsResult, classificationResult] = await Promise.allSettled([
        fetchWithAuth(`/documents/${id}/quality`, { timeoutMs: 60_000, silentTimeout: true }),
        fetchWithAuth(`/documents/${id}/comments`, { timeoutMs: 60_000, silentTimeout: true }),
        fetchWithAuth(`/documents/organization/classification-rules/documents/${id}/history`, {
          timeoutMs: 60_000,
          silentTimeout: true,
        }),
      ]);
      if (qualityResult.status === "fulfilled" && qualityResult.value.ok)
        setQuality((await qualityResult.value.json()) as QualityReport);
      if (commentsResult.status === "fulfilled" && commentsResult.value.ok)
        setComments((await commentsResult.value.json()) as DocumentComment[]);
      if (classificationResult.status === "fulfilled" && classificationResult.value.ok) {
        setClassificationHistory(
          ((await classificationResult.value.json()) as { items?: ClassificationHistoryItem[] })
            .items ?? [],
        );
      }

      try {
        const versionsRes = (await fetchWithAuth(`/documents/${id}/versions`, {
          timeoutMs: 60_000,
          silentTimeout: true,
        })) as Response;
        if (versionsRes.ok) {
          const data = (await versionsRes.json()) as VersionsResponse;
          setVersions(data.versions);
        }
      } catch (e) {
        console.error("Failed to fetch versions", e);
      }

      // The document shell and fragments are useful immediately. Full text
      // can be large, so it must not block the first render of the page.
      setLoading(false);

      try {
        const fullRes = (await fetchWithAuth(`/documents/${id}/full-text`, {
          timeoutMs: 60_000,
          silentTimeout: true,
        })) as Response;
        if (fullRes.ok) {
          const data = await fullRes.json();
          setFullText(data.content);
        }
      } catch (e) {
        console.error("Failed to fetch full text", e);
      } finally {
        setFullTextLoading(false);
      }
    } catch (error) {
      console.error("Failed to fetch document details", error);
    } finally {
      setLoading(false);
    }
  }, [fetchChunks, id]);

  useEffect(() => {
    if (!id || !quality?.page_numbers.length || !doc?.content_type.includes("pdf")) return;
    let cancelled = false;
    const createdUrls: string[] = [];
    const loadThumbnails = async () => {
      const entries = await Promise.all(
        quality.page_numbers.slice(0, 12).map(async (page) => {
          const response = (await fetchWithAuth(
            `/documents/${id}/pages/${page}/thumbnail`,
          )) as Response;
          if (!response.ok) return null;
          const blob = await response.blob();
          const url = URL.createObjectURL(blob);
          createdUrls.push(url);
          return [page, url] as const;
        }),
      );
      if (!cancelled)
        setThumbnailUrls(
          Object.fromEntries(
            entries.filter((entry): entry is readonly [number, string] => entry !== null),
          ),
        );
    };
    void loadThumbnails();
    return () => {
      cancelled = true;
      createdUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [doc?.content_type, id, quality?.page_numbers]);

  useEffect(() => {
    if (!id || previewPage === null) return;
    let cancelled = false;
    // Preview loading state is intentionally synchronized with the selected page.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPreviewLoading(true);
    setPreviewError(null);
    setPreviewText(null);
    void (async () => {
      try {
        const response = (await fetchWithAuth(`/documents/${id}/pages/${previewPage}`)) as Response;
        if (!response.ok) throw new Error("This page preview is unavailable.");
        const contentType = response.headers.get("content-type") ?? "";
        if (contentType.startsWith("image/")) {
          const nextUrl = URL.createObjectURL(await response.blob());
          if (cancelled) URL.revokeObjectURL(nextUrl);
          else
            setPreviewUrl((current) => {
              if (current) URL.revokeObjectURL(current);
              return nextUrl;
            });
        } else {
          const text = await response.text();
          if (!cancelled) {
            setPreviewUrl((current) => {
              if (current) URL.revokeObjectURL(current);
              return null;
            });
            setPreviewText(text);
          }
        }
      } catch (error) {
        if (!cancelled) {
          setPreviewUrl(null);
          setPreviewError(
            error instanceof Error ? error.message : "This page preview is unavailable.",
          );
        }
      } finally {
        if (!cancelled) setPreviewLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, previewPage]);

  const runAiAction = async () => {
    if (!id) return;
    setAiBusy(true);
    try {
      const response = (await fetchWithAuth(`/documents/${id}/actions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: aiAction }),
      })) as Response;
      if (!response.ok) throw new Error("The document action could not be completed.");
      const data = (await response.json()) as {
        answer?: unknown;
        citations?: Array<Record<string, unknown>>;
      };
      setAiAnswer(
        typeof data.answer === "string" ? data.answer : JSON.stringify(data.answer, null, 2),
      );
      setAiCitations(Array.isArray(data.citations) ? data.citations : []);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "The document action failed.");
    } finally {
      setAiBusy(false);
    }
  };

  const closePdfPreview = () => {
    setPreviewPage(null);
    setPreviewError(null);
    setPreviewUrl((current) => {
      if (current) URL.revokeObjectURL(current);
      return null;
    });
    setPreviewText(null);
  };

  const handleDownload = async () => {
    if (!doc || downloading) return;
    setDownloading(true);
    try {
      const response = (await fetchWithAuth(`/documents/${doc.document_id}/download`)) as Response;
      if (!response.ok) throw new Error("Unable to download the original file.");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = doc.filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      console.error("Document download failed", error);
      await averqelAlert(
        error instanceof Error ? error.message : "Unable to download the original file.",
      );
    } finally {
      setDownloading(false);
    }
  };

  const pdfPreviewOverlay =
    previewPage !== null && typeof document !== "undefined"
      ? createPortal(
          <div
            className="fixed inset-0 z-[10000] flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-md"
            role="dialog"
            aria-label={`${doc?.content_type === "application/pdf" ? "PDF" : "Document"} page ${previewPage} preview`}
          >
            <div className="bg-background border-primary/25 w-full max-w-5xl overflow-hidden rounded-2xl border p-3 shadow-2xl">
              <div className="flex items-center justify-between gap-3 pb-3">
                <p className="text-foreground text-xs font-bold tracking-widest uppercase">
                  Page {previewPage}
                </p>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setPreviewScale((value) => Math.max(0.5, value - 0.25))}
                    className="theme-pill rounded-xl p-2"
                    aria-label="Zoom out"
                  >
                    <ZoomOut size={15} />
                  </button>
                  <span className="text-muted-foreground min-w-12 text-center text-xs">
                    {Math.round(previewScale * 100)}%
                  </span>
                  <button
                    type="button"
                    onClick={() => setPreviewScale((value) => Math.min(2.5, value + 0.25))}
                    className="theme-pill rounded-xl p-2"
                    aria-label="Zoom in"
                  >
                    <ZoomIn size={15} />
                  </button>
                  <button
                    type="button"
                    onClick={closePdfPreview}
                    className="theme-pill rounded-xl p-2"
                    aria-label="Close preview"
                  >
                    <X size={15} />
                  </button>
                </div>
              </div>
              <div className="flex max-h-[82vh] min-h-48 items-center justify-center overflow-auto rounded-xl bg-black/10 p-4 text-center">
                {previewLoading ? (
                  <AverQelLoader className="text-primary animate-spin" size={28} />
                ) : previewError ? (
                  <div className="flex flex-col items-center gap-4">
                    <p className="text-danger max-w-md text-sm font-bold">{previewError}</p>
                    <button
                      type="button"
                      onClick={() => void handleDownload()}
                      className="bg-primary text-primary-foreground inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold"
                    >
                      <Download size={14} /> Download original file
                    </button>
                  </div>
                ) : previewUrl ? (
                  <img
                    src={previewUrl}
                    alt={`Document page ${previewPage}`}
                    style={{
                      transform: `scale(${previewScale})`,
                      transformOrigin: "center center",
                    }}
                    className="mx-auto max-w-full rounded-lg shadow-lg transition-transform"
                  />
                ) : previewText !== null ? (
                  <pre
                    style={{ transform: `scale(${previewScale})`, transformOrigin: "top center" }}
                    className="theme-code-surface min-h-64 w-full max-w-4xl overflow-auto rounded-lg p-5 text-left text-xs leading-6 whitespace-pre-wrap shadow-lg transition-transform"
                  >
                    {previewText}
                  </pre>
                ) : (
                  <p className="text-muted-foreground text-sm">Preview unavailable.</p>
                )}
              </div>
            </div>
          </div>,
          document.body,
        )
      : null;

  const addComment = async () => {
    if (!id || !commentDraft.trim()) return;
    setCommentBusy(true);
    try {
      const response = (await fetchWithAuth(`/documents/${id}/comments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          content: commentDraft.trim(),
          mentions: extractMentionIds(commentDraft.trim()),
        }),
      })) as Response;
      if (!response.ok) throw new Error("Unable to save comment.");
      const created = (await response.json()) as DocumentComment;
      setComments((current) => [...current, created]);
      setCommentDraft("");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to save comment.");
    } finally {
      setCommentBusy(false);
    }
  };

  const createShareLink = async () => {
    if (!id) return;
    setShareBusy(true);
    try {
      const response = (await fetchWithAuth(`/documents/${id}/share-links`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expires_in_seconds: 86_400 }),
      })) as Response;
      if (!response.ok) throw new Error("Unable to create share link.");
      const data = (await response.json()) as { id?: string; share_token?: string };
      setShareLink(data.id && data.share_token ? { id: data.id, token: data.share_token } : null);
      toast.success("Share link created for 24 hours.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to create share link.");
    } finally {
      setShareBusy(false);
    }
  };

  const updateComment = async (comment: DocumentComment) => {
    const content = (await averqelPrompt("Edit comment", comment.content))?.trim();
    if (!id || !content || content === comment.content) return;
    const response = (await fetchWithAuth(`/documents/comments/${comment.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content, mentions: extractMentionIds(content) }),
    })) as Response;
    if (!response.ok) {
      toast.error("Unable to edit comment.");
      return;
    }
    const updated = (await response.json()) as DocumentComment;
    setComments((current) => current.map((item) => (item.id === updated.id ? updated : item)));
  };

  const deleteComment = async (commentId: string) => {
    if (!(await averqelConfirm("Delete this comment? This cannot be undone."))) return;
    const response = (await fetchWithAuth(`/documents/comments/${commentId}`, {
      method: "DELETE",
    })) as Response;
    if (!response.ok) {
      toast.error("Unable to delete comment.");
      return;
    }
    setComments((current) => current.filter((item) => item.id !== commentId));
  };

  const handleLoadMoreChunks = useCallback(async () => {
    if (loadingMoreChunks || !hasMoreChunks) {
      return;
    }
    setLoadingMoreChunks(true);
    try {
      await fetchChunks(chunks.length, true);
    } finally {
      setLoadingMoreChunks(false);
    }
  }, [chunks.length, fetchChunks, hasMoreChunks, loadingMoreChunks]);

  const handleSendToNote = async (content: string) => {
    try {
      await saveDocumentContentToDeepSpace({
        title: `Extract: ${doc?.filename.slice(0, 40) || "Document"}`,
        contentHtml: textToSafeNoteHtml(content),
      });
      toast.success("Content added to your active DeepSpace note.");
    } catch (err) {
      console.error("Send to note failed", err);
      toast.error(err instanceof Error ? err.message : "Failed to send to notes.");
    }
  };

  const handleResume = async () => {
    if (!id || resuming) return;
    setResuming(true);
    try {
      const response = (await fetchWithAuth(`/documents/${id}/resume`, {
        method: "POST",
      })) as Response;
      const payload = await response.json().catch(() => null);
      if (!response.ok) throw new Error(payload?.message || "Unable to resume ingestion.");
      toast.success("Ingestion resumed from the last committed checkpoint.");
      await fetchData();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to resume ingestion.");
    } finally {
      setResuming(false);
    }
  };

  const compareVersion = async (versionId: string) => {
    if (!id || versionId === id) return;
    const response = (await fetchWithAuth(
      `/documents/${id}/versions/diff?compare_to=${versionId}`,
    )) as Response;
    if (!response.ok) {
      toast.error("Unable to compare document versions.");
      return;
    }
    setVersionDiff((await response.json()) as VersionDiffResponse);
  };

  const restoreVersion = async (versionId: string) => {
    if (!id || restoringVersion) return;
    setRestoringVersion(versionId);
    try {
      const response = (await fetchWithAuth(`/documents/${id}/versions/${versionId}/restore`, {
        method: "POST",
      })) as Response;
      if (!response.ok) throw new Error("Unable to restore this version.");
      toast.success("Version restored and queued for indexing.");
      await fetchData();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Unable to restore version.");
    } finally {
      setRestoringVersion(null);
    }
  };

  useEffect(() => {
    if (!id) return;
    queueMicrotask(() => void fetchData());
  }, [fetchData, id]);

  useRealtimeEvents(
    (event) => {
      if (!id || event.data?.document_id !== id) return;
      void fetchData();
    },
    ["documents"],
  );

  // SSE is the fast path. This bounded reconciliation keeps OCR-derived
  // Reader Mode and fragments current if an event is briefly missed while an
  // ingestion worker is still processing the document.
  useEffect(() => {
    const currentStatus = status?.status ?? doc?.status;
    if (
      !id ||
      (["indexed", "completed", "failed", "dead_lettered"].includes(currentStatus ?? "") &&
        !status?.recovery_available)
    ) {
      return;
    }
    const intervalId = window.setInterval(() => void fetchData(), 2000);
    return () => window.clearInterval(intervalId);
  }, [doc?.status, fetchData, id, status?.recovery_available, status?.status]);

  const formatBytes = (bytes: number) => {
    if (bytes === 0) return "0 Bytes";
    const k = 1024;
    const sizes = ["Bytes", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  };

  const steps = [
    { id: "security", label: "Security scan", icon: <ShieldCheck size={18} /> },
    { id: "queued", label: "Queued", icon: <Clock size={18} /> },
    { id: "downloading", label: "Downloading", icon: <Download size={18} /> },
    { id: "parsing", label: "Parsing", icon: <Maximize2 size={18} /> },
    { id: "chunking", label: "Chunking", icon: <Database size={18} /> },
    { id: "embedding", label: "Embedding", icon: <Sparkles size={18} /> },
    { id: "indexed", label: "Indexed", icon: <CheckCircle2 size={18} /> },
  ];

  const activePipelineStatus =
    status?.active_stage || status?.ingestion_status || status?.status || doc?.status || "queued";
  const normalizedStatus = activePipelineStatus === "completed" ? "indexed" : activePipelineStatus;
  const currentStepIdx = steps.findIndex((s) => s.id === normalizedStatus);
  // Documents are created only after the upload security gate passes. Keep
  // that gate visible as a completed first step without inventing a worker
  // status that the ingestion API does not expose.
  const boundedStepIndex = currentStepIdx >= 0 ? currentStepIdx : 1;
  const isFailed =
    (status?.status || doc?.status) === "failed" ||
    (status?.status || doc?.status) === "dead_lettered";
  const overallProgress = status?.processing_progress ?? doc?.processing_progress ?? 0;

  const cleanText = (text: string) => {
    // Merge lines that don't end in a period or other terminal punctuation
    return text
      .split("\n")
      .map((line) => line.trim())
      .join(" ")
      .replace(/\s+/g, " ")
      .replace(/([.?!])\s+/g, "$1\n\n");
  };

  const handleTextSelection = (e: React.MouseEvent) => {
    const sel = window.getSelection();
    const text = sel?.toString().trim();
    if (text && text.length > 5) {
      setSelection({
        text,
        x: e.clientX,
        y: e.clientY - 40,
      });
    } else {
      setSelection(null);
    }
  };

  return {
    loading,
    activePipelineStatus,
    addComment,
    aiAction,
    aiActionButtonRef,
    aiActionMenuOpen,
    aiAnswer,
    aiBusy,
    aiCitations,
    boundedStepIndex,
    chunks,
    classificationHistory,
    cleanText,
    commentBusy,
    commentDraft,
    comments,
    compareVersion,
    createShareLink,
    deleteComment,
    doc,
    downloading,
    formatBytes,
    fullText,
    fullTextLoading,
    handleDownload,
    handleLoadMoreChunks,
    handleResume,
    handleSendToNote,
    handleTextSelection,
    hasMoreChunks,
    id,
    isFailed,
    loadingMoreChunks,
    normalizedStatus,
    overallProgress,
    pdfPreviewOverlay,
    previewPage,
    previewScale,
    quality,
    restoreVersion,
    restoringVersion,
    resuming,
    runAiAction,
    selection,
    setAiAction,
    setAiActionMenuOpen,
    setCommentDraft,
    setPreviewPage,
    setPreviewScale,
    setSelection,
    setShowSecurityVerification,
    setVersionDiff,
    setViewMode,
    shareBusy,
    shareLink,
    showSecurityVerification,
    status,
    steps,
    thumbnailUrls,
    totalChunks,
    updateComment,
    versionDiff,
    versions,
    viewMode,
  };
}
