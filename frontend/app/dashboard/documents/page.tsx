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
import DocumentOrganizationPanel from "./DocumentOrganizationPanel";
import { averqelPrompt } from "@/app/components/ui/overlays/AverQelDialogHost";
import { LibraryPreview } from "../deepspace/_components/library/DeepSpaceLibraryPreview";
import {
  libraryFileKind,
  libraryFileSupportsServerPagePreview,
} from "../deepspace/_components/library/DeepSpaceLibraryFormats";
import { clearQueryDraftFiles } from "../query/_lib/query-uploads";
import QueryUploadActivity from "./_components/QueryUploadActivity";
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
} from "./_components/documents-hub-shared";
import { useDocumentsHub } from "./_components/useDocumentsHub";

export default function DocumentsPage() {
  const {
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
  } = useDocumentsHub();

  return (
    <div className="documents-theme-scope space-y-10">
      <motion.div initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }}>
        <DashboardSectionHeader
          title="Documents Hub"
          subtitle="Secure document ingestion and intelligence"
          icon={FileText}
          accentClassName="bg-emerald-500 text-emerald-500"
          accentGlowClassName="shadow-[0_0_20px_rgba(16,185,129,0.35)]"
          actions={
            <>
              <button
                onClick={() => setIsSourcesOpen(true)}
                className="theme-pill hover-yellow border-accent/10 h-12 px-6 transition-all"
              >
                <Database size={18} className="stroke-[2.5]" />
                <span className="font-bold">Sources</span>
              </button>
              <button
                onClick={() => setShowFormats(true)}
                className="theme-pill hover-yellow border-accent/10 h-12 px-6 transition-all"
              >
                <ListChecks size={18} className="stroke-[2.5]" />
                <span className="font-bold">Protocol Matrix</span>
              </button>
              <button
                onClick={() => fetchDocuments()}
                disabled={loading}
                className="bg-foreground/5 text-foreground/40 hover:text-primary hover:bg-primary/10 border-glass-border flex h-12 w-12 items-center justify-center rounded-2xl border transition-all hover:scale-105 disabled:opacity-50"
              >
                {loading ? (
                  <AverQelLoader size={20} className="text-primary" />
                ) : (
                  <RefreshCcw size={20} className="stroke-[2.5]" />
                )}
              </button>
              <button
                onClick={() => setIsUploadOpen(true)}
                className="bg-primary text-primary-foreground shadow-primary/20 flex h-12 items-center gap-3 rounded-2xl px-8 text-sm font-black tracking-widest uppercase shadow-xl transition-all hover:scale-[1.03] hover:brightness-110 active:scale-95"
              >
                <Upload size={18} className="stroke-[2.5]" />
                Add documents
              </button>
            </>
          }
        />
      </motion.div>

      <QueryUploadActivity
        ownerId={uploadOwnerId}
        documentIds={new Set(documents.map((item) => item.document_id))}
        formatBytes={formatBytes}
      />

      <div className="theme-panel flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
        {savedViewId ? (
          <div className="bg-primary/10 text-primary border-primary/20 flex w-full items-center justify-between gap-3 rounded-xl border px-3 py-2 text-xs font-bold sm:w-auto sm:shrink-0">
            <span className="inline-flex items-center gap-1.5">
              Live view:{" "}
              {activeSavedViewName ?? (
                <>
                  <AverQelLoader size={11} className="text-primary" aria-hidden="true" /> Loading…
                </>
              )}
            </span>
            <button
              type="button"
              onClick={() => router.replace("/dashboard/documents")}
              className="text-primary/70 hover:text-primary underline underline-offset-2"
            >
              Clear
            </button>
          </div>
        ) : null}
        {smartCollectionId ? (
          <div className="bg-primary/10 text-primary border-primary/20 flex w-full items-center justify-between gap-3 rounded-xl border px-3 py-2 text-xs font-bold sm:w-auto sm:shrink-0">
            <span>Smart Collection results</span>
            <button
              type="button"
              onClick={() => router.replace("/dashboard/documents")}
              className="text-primary/70 hover:text-primary underline underline-offset-2"
            >
              Clear
            </button>
          </div>
        ) : null}
        <div className="relative min-w-0 flex-1">
          <Search
            className="text-foreground/35 pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2"
            size={17}
          />
          <input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="Search documents by filename..."
            aria-label="Search documents"
            disabled={Boolean(savedViewId || smartCollectionId)}
            className="border-glass-border bg-background/60 text-foreground placeholder:text-foreground/35 focus:border-primary/50 h-11 w-full rounded-xl border pr-4 pl-10 text-sm transition-colors outline-none"
          />
        </div>
        {searchQuery && (
          <button
            type="button"
            onClick={() => setSearchQuery("")}
            className="text-foreground/50 hover:text-primary h-10 rounded-lg px-3 text-xs font-bold transition-colors"
          >
            Clear search
          </button>
        )}
        <motion.button
          type="button"
          disabled={Boolean(savedViewId || smartCollectionId)}
          onClick={() => setQuarantineOnly((value) => !value)}
          whileTap={{ scale: 0.96 }}
          className={`theme-pill h-10 min-w-36 px-3 text-xs font-bold transition-colors duration-300 ${quarantineOnly ? "border-warning/40 text-warning shadow-[0_0_18px_rgba(245,158,11,0.14)]" : ""} ${savedViewId || smartCollectionId ? "cursor-not-allowed opacity-50" : ""}`}
        >
          <AnimatePresence mode="wait" initial={false}>
            <motion.span
              key={quarantineOnly ? "showing-quarantine" : "review-quarantine"}
              initial={{ opacity: 0, y: 5 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -5 }}
              transition={{ duration: 0.18 }}
            >
              {quarantineOnly ? "Showing quarantine" : "Review quarantine"}
            </motion.span>
          </AnimatePresence>
        </motion.button>
        <RoundedTagFilter
          value={tagFilter}
          options={bulkTags}
          disabled={Boolean(savedViewId || smartCollectionId)}
          onChange={setTagFilter}
        />
        {tagFilter ? (
          <button
            type="button"
            onClick={() => setTagFilter("")}
            className="text-foreground/50 hover:text-primary px-2 text-xs font-bold"
          >
            Clear tag
          </button>
        ) : null}
        <div
          role="group"
          aria-label="Documents view mode"
          className="border-glass-border bg-background/60 inline-flex h-10 items-center rounded-xl border p-0.5"
        >
          <button
            type="button"
            onClick={() => setHubViewMode("list")}
            className={`inline-flex h-full items-center gap-1.5 rounded-lg px-3 text-xs font-bold transition-colors ${
              hubViewMode === "list"
                ? "bg-primary text-primary-foreground"
                : "text-foreground/60 hover:text-foreground"
            }`}
          >
            <List size={13} />
            List
          </button>
          <button
            type="button"
            onClick={() => setHubViewMode("graph")}
            className={`inline-flex h-full items-center gap-1.5 rounded-lg px-3 text-xs font-bold transition-colors ${
              hubViewMode === "graph"
                ? "bg-primary text-primary-foreground"
                : "text-foreground/60 hover:text-foreground"
            }`}
          >
            <Network size={13} />
            Graph
          </button>
        </div>
      </div>

      <DocumentOrganizationPanel />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ["Indexed", observability?.indexed_documents ?? "—"],
          ["Active jobs", observability?.active_ingestion_jobs ?? "—"],
          ["Failures", observability?.failed_documents ?? "—"],
          ["Duplicate files", duplicateCount ?? "—"],
        ].map(([label, value]) => (
          <div key={label} className="theme-panel flex items-center gap-3 p-4">
            <Activity size={16} className="text-primary" />
            <div>
              <p className="text-foreground/45 text-[9px] font-black tracking-widest uppercase">
                {label}
              </p>
              <p className="text-foreground mt-1 text-lg font-black tabular-nums">{value}</p>
            </div>
          </div>
        ))}
      </div>

      {selectedDocumentIds.size > 0 ? (
        <div className="theme-panel flex flex-wrap items-center gap-2 p-3">
          <span className="text-primary mr-2 text-xs font-bold">
            {selectedDocumentIds.size} selected
          </span>
          {(["retry", "resume", "reprocess"] as const).map((operation) => (
            <button
              key={operation}
              type="button"
              onClick={() => void runBulkOperation(operation)}
              disabled={bulkBusy}
              className="theme-pill px-3 py-2 text-[10px] font-bold uppercase disabled:opacity-50"
            >
              {operation}
            </button>
          ))}
          <button
            type="button"
            onClick={() => void runBulkMetadataOperation("tag")}
            disabled={bulkBusy}
            className="theme-pill px-3 py-2 text-[10px] font-bold uppercase disabled:opacity-50"
          >
            Add tags
          </button>
          <button
            type="button"
            onClick={() => void runBulkMetadataOperation("untag")}
            disabled={bulkBusy}
            className="theme-pill px-3 py-2 text-[10px] font-bold uppercase disabled:opacity-50"
          >
            Remove tags
          </button>
          <button
            type="button"
            onClick={() => void runBulkMetadataOperation("move")}
            disabled={bulkBusy}
            className="theme-pill px-3 py-2 text-[10px] font-bold uppercase disabled:opacity-50"
          >
            Move
          </button>
          <button
            type="button"
            onClick={() => void runBulkOperation("export")}
            disabled={bulkBusy}
            className="theme-pill flex items-center gap-1 px-3 py-2 text-[10px] font-bold uppercase disabled:opacity-50"
          >
            <Download size={13} /> Export
          </button>
          <button
            type="button"
            onClick={() => setSelectedDocumentIds(new Set())}
            className="text-foreground/50 ml-auto px-2 py-2 text-[10px] font-bold"
          >
            Clear
          </button>
        </div>
      ) : null}

      {loading ? (
        <div className="theme-panel divide-glass-border divide-y">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="flex animate-pulse items-center gap-6 p-6">
              <div className="bg-foreground/5 h-10 w-10 rounded-xl" />
              <div className="flex-1 space-y-2">
                <div className="bg-foreground/5 h-4 w-1/4 rounded" />
                <div className="bg-foreground/5 h-3 w-1/6 rounded" />
              </div>
              <div className="bg-foreground/5 h-6 w-20 rounded-full" />
            </div>
          ))}
        </div>
      ) : error ? (
        <EmptyState
          icon={<FolderOpen size={28} />}
          title="Documents unavailable"
          description={error}
        />
      ) : documents.length > 0 && hubViewMode === "graph" ? (
        <KnowledgeGraphViewer
          title="Documents Hub Knowledge Graph"
          subtitle="Explore ingested files, tags, formats, and document relationships"
          nodes={(() => {
            const graphNodes: KnowledgeGraphNode[] = [];
            const seenTypes = new Set<string>();
            const seenTags = new Set<string>();
            for (const doc of documents) {
              const docColor = doc.quarantined
                ? "#f59e0b"
                : doc.status === "failed" || doc.status === "dead_lettered"
                  ? "#ef4444"
                  : doc.status === "completed" || doc.status === "indexed"
                    ? "#10b981"
                    : "#06b6d4";
              graphNodes.push({
                id: `doc:${doc.document_id}`,
                label: doc.filename,
                category: doc.quarantined ? "Quarantined" : "Document",
                color: docColor,
                size: 12,
                summary: `${doc.content_type || "file"} · ${doc.status}`,
                tags: (doc.tags ?? []).map((t) => t.name),
                metadata: {
                  Status: doc.status,
                  Type: doc.content_type,
                  "Size (KB)": Math.max(1, Math.round((doc.size_bytes || 0) / 1024)),
                  Yield:
                    doc.information_yield !== null && doc.information_yield !== undefined
                      ? `${Math.round(doc.information_yield * 100)}%`
                      : "—",
                },
              });

              const ext = (
                doc.filename.split(".").pop() ||
                doc.content_type ||
                "file"
              ).toUpperCase();
              const typeId = `type:${ext}`;
              if (!seenTypes.has(typeId)) {
                seenTypes.add(typeId);
                graphNodes.push({
                  id: typeId,
                  label: ext,
                  category: "Format",
                  color: "#6366f1",
                  size: 10,
                  summary: `${ext} documents`,
                });
              }

              for (const tag of doc.tags ?? []) {
                const tagId = `tag:${tag.id || tag.name}`;
                if (!seenTags.has(tagId)) {
                  seenTags.add(tagId);
                  graphNodes.push({
                    id: tagId,
                    label: `#${tag.name}`,
                    category: "Tag",
                    color: tag.color || "#a855f7",
                    size: 9,
                    summary: `Documents tagged #${tag.name}`,
                  });
                }
              }
            }
            return graphNodes;
          })()}
          edges={(() => {
            const graphEdges: KnowledgeGraphEdge[] = [];
            for (const doc of documents) {
              const docId = `doc:${doc.document_id}`;
              const ext = (
                doc.filename.split(".").pop() ||
                doc.content_type ||
                "file"
              ).toUpperCase();
              graphEdges.push({
                id: `${docId}->type:${ext}`,
                source: docId,
                target: `type:${ext}`,
                label: "format",
                category: "Format",
                color: "#6366f1",
              });
              for (const tag of doc.tags ?? []) {
                graphEdges.push({
                  id: `${docId}->tag:${tag.id || tag.name}`,
                  source: docId,
                  target: `tag:${tag.id || tag.name}`,
                  label: "tagged",
                  category: "Tag Link",
                  color: "#a855f7",
                });
              }
            }
            return graphEdges;
          })()}
          emptyMessage="No documents to graph."
          actions={[
            {
              label: "Inspect Document",
              variant: "primary",
              onClick: (node) => {
                const id = node.id.replace(/^doc:/, "");
                const doc = documents.find((d) => d.document_id === id);
                if (doc) setInspectorTarget({ id: doc.document_id, name: doc.filename });
              },
            },
            {
              label: "Ask in Query",
              variant: "secondary",
              onClick: (node) => {
                const id = node.id.replace(/^doc:/, "");
                const doc = documents.find((d) => d.document_id === id);
                if (doc)
                  router.push(`/dashboard/query?docId=${encodeURIComponent(doc.document_id)}`);
              },
            },
          ]}
        />
      ) : documents.length > 0 ? (
        <motion.div
          key={
            savedViewId ??
            smartCollectionId ??
            (quarantineOnly ? "quarantine-results" : "document-results")
          }
          layout
          className="theme-panel overflow-hidden"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
        >
          {/* Desktop Table View */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full text-left">
              <thead className="text-foreground/40 border-glass-border border-b text-[10px] font-black tracking-[0.2em] uppercase">
                <tr>
                  <th className="px-6 py-5">
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedDocumentIds(
                          selectedDocumentIds.size === documents.length
                            ? new Set()
                            : new Set(documents.map((doc) => doc.document_id)),
                        )
                      }
                      title="Select all"
                    >
                      <CheckSquare size={16} className="text-primary" />
                    </button>
                  </th>
                  <th className="px-6 py-5">Source Node</th>
                  <th className="px-6 py-5">Status Pipeline</th>
                  <th className="px-6 py-5">Intelligence Yield</th>
                  <th className="px-6 py-5 text-right">Size</th>
                  <th className="px-6 py-5 text-right">Indexed At</th>
                  <th className="px-6 py-5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-glass-border divide-y">
                {documents.map((doc) => (
                  <tr
                    key={doc.document_id}
                    className="group hover:bg-primary/[0.02] transition-colors"
                  >
                    <td className="px-6 py-5">
                      <button
                        type="button"
                        onClick={() => toggleDocumentSelection(doc.document_id)}
                        aria-label={`Select ${doc.filename}`}
                      >
                        {selectedDocumentIds.has(doc.document_id) ? (
                          <CheckSquare size={16} className="text-primary" />
                        ) : (
                          <Square size={16} className="text-foreground/30" />
                        )}
                      </button>
                    </td>
                    <td className="px-6 py-5">
                      <div className="flex items-center gap-4">
                        <div className="bg-primary/5 text-primary border-primary/10 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border">
                          <FileText size={18} className="stroke-[2.5]" />
                        </div>
                        <div className="min-w-0">
                          <Link
                            href={`/dashboard/documents/${doc.document_id}`}
                            prefetch={false}
                            className="text-foreground hover:text-primary focus-visible:ring-primary/50 block truncate text-sm leading-tight font-bold transition-colors focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none"
                            aria-label={`Open ${doc.filename}`}
                          >
                            {doc.filename}
                          </Link>
                          <p className="text-foreground/35 mt-1 text-[10px] font-bold tracking-widest uppercase">
                            {doc.content_type.split("/")[1] || "DOC"}
                          </p>
                          {doc.tags?.length ? (
                            <div className="mt-2 flex flex-wrap gap-1">
                              {doc.tags.map((tag) => (
                                <span
                                  key={tag.id}
                                  className="border-primary/20 bg-primary/5 text-primary rounded-md border px-1.5 py-0.5 text-[9px] font-bold"
                                >
                                  {tag.name}
                                </span>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-5">
                      <div className="flex items-center gap-3">
                        {doc.quarantined ? (
                          <span className="theme-pill !bg-danger/10 !border-danger/20 !text-danger">
                            Quarantined
                          </span>
                        ) : (
                          <span
                            className={`theme-pill border px-2.5 py-1 text-[10px] font-black tracking-widest uppercase shadow-sm ${statusColors[doc.status] || "!text-foreground/40 !bg-foreground/5 !border-foreground/10"}`}
                          >
                            {doc.status}
                          </span>
                        )}
                        <span className="text-foreground/30 hidden text-[11px] font-bold tabular-nums sm:inline">
                          {doc.processing_progress}%
                        </span>
                      </div>
                      <p className="text-foreground/35 mt-2 text-[10px] font-bold tracking-[0.18em] uppercase">
                        {doc.status === "indexed"
                          ? "Pipeline complete"
                          : `${doc.status} in progress`}
                      </p>
                      {(doc.processing_progress > 0 ||
                        doc.status === "queued" ||
                        doc.status === "downloading") && (
                        <div className="bg-foreground/5 mt-3 h-1.5 w-full max-w-[100px] overflow-hidden rounded-full">
                          <div
                            className="bg-primary h-full rounded-full shadow-[0_0_10px_rgba(var(--primary),0.3)] transition-all duration-700"
                            style={{ width: `${doc.processing_progress}%` }}
                          />
                        </div>
                      )}
                    </td>
                    <td className="px-6 py-5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="theme-pill !bg-primary/5 !border-primary/20 !text-primary/70">
                          {Math.round((doc.extraction_coverage_score ?? 0) * 100)}%
                        </span>
                        {doc.extraction_ocr_used && (
                          <span className="theme-pill !bg-warning/10 !border-warning/20 !text-warning">
                            OCR
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="text-foreground/40 px-6 py-5 text-right font-mono text-[11px] font-bold">
                      {formatBytes(doc.size_bytes)}
                    </td>
                    <td className="text-foreground/40 px-6 py-5 text-right text-[11px] font-bold">
                      {new Date(doc.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-6 py-5 text-right">
                      <div className="flex items-center justify-end gap-2 opacity-40 transition-opacity group-hover:opacity-100">
                        <button
                          onClick={() => openRawViewer(doc.document_id, doc.filename)}
                          className="text-foreground/40 hover:text-primary hover:bg-primary/10 rounded-xl p-2.5 transition-all"
                          title="View Raw Document"
                        >
                          <Eye size={17} className="stroke-[2.5]" />
                        </button>
                        <button
                          onClick={() =>
                            setInspectorTarget({ id: doc.document_id, name: doc.filename })
                          }
                          className="text-foreground/40 hover:text-primary hover:bg-primary/10 rounded-xl p-2.5 transition-all"
                          title="Inspect Metadata"
                        >
                          <Database size={17} className="stroke-[2.5]" />
                        </button>
                        {canManageDocuments &&
                          (doc.status === "failed" || doc.status === "dead_lettered") && (
                            <button
                              onClick={() => reingestDocument(doc.document_id, doc.filename)}
                              className="text-foreground/40 rounded-xl p-2.5 transition-all hover:bg-emerald-500/10 hover:text-emerald-500"
                              title="Retry Vectorization"
                            >
                              <RefreshCcw size={17} className="stroke-[2.5]" />
                            </button>
                          )}
                        {canManageDocuments && (
                          <button
                            onClick={() => deleteDocument(doc.document_id, doc.filename)}
                            className="text-foreground/40 hover:text-danger hover:bg-danger/10 rounded-xl p-2.5 transition-all"
                            title="Delete document"
                            aria-label={`Delete ${doc.filename}`}
                          >
                            <Trash2 size={17} className="stroke-[2.5]" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mobile Card View */}
          <div className="divide-glass-border space-y-4 divide-y md:hidden">
            {documents.map((doc) => (
              <div key={doc.document_id} className="p-5">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="bg-primary/5 text-primary border-primary/10 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border">
                      <FileText size={18} className="stroke-[2.5]" />
                    </div>
                    <div className="min-w-0">
                      <Link
                        href={`/dashboard/documents/${doc.document_id}`}
                        prefetch={false}
                        className="text-foreground hover:text-primary focus-visible:ring-primary/50 block truncate text-sm leading-tight font-bold transition-colors focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none"
                        aria-label={`Open ${doc.filename}`}
                      >
                        {doc.filename}
                      </Link>
                      <div className="mt-1 flex items-center gap-2">
                        <span className="text-foreground/35 text-[10px] font-bold tracking-widest uppercase">
                          {doc.content_type.split("/")[1] || "DOC"}
                        </span>
                        <span className="text-foreground/20 text-[10px]">•</span>
                        <span className="text-foreground/35 text-[10px] font-bold">
                          {formatBytes(doc.size_bytes)}
                        </span>
                      </div>
                      {doc.tags?.length ? (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {doc.tags.map((tag) => (
                            <span
                              key={tag.id}
                              className="border-primary/20 bg-primary/5 text-primary rounded-md border px-1.5 py-0.5 text-[9px] font-bold"
                            >
                              {tag.name}
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => toggleDocumentSelection(doc.document_id)}
                      aria-label={`Select ${doc.filename}`}
                      className="text-foreground/40 flex h-9 w-9 items-center justify-center rounded-lg"
                    >
                      {selectedDocumentIds.has(doc.document_id) ? (
                        <CheckSquare size={16} className="text-primary" />
                      ) : (
                        <Square size={16} />
                      )}
                    </button>
                    <button
                      onClick={() => openRawViewer(doc.document_id, doc.filename)}
                      aria-label={`View ${doc.filename}`}
                      className="text-foreground/40 bg-foreground/5 flex h-9 w-9 items-center justify-center rounded-lg"
                    >
                      <Eye size={15} />
                    </button>
                    <button
                      onClick={() =>
                        setInspectorTarget({ id: doc.document_id, name: doc.filename })
                      }
                      aria-label={`Inspect ${doc.filename}`}
                      className="text-foreground/40 bg-foreground/5 flex h-9 w-9 items-center justify-center rounded-lg"
                    >
                      <Database size={15} />
                    </button>
                    {canManageDocuments &&
                      (doc.status === "failed" || doc.status === "dead_lettered") && (
                        <button
                          onClick={() => reingestDocument(doc.document_id, doc.filename)}
                          aria-label={`Re-ingest ${doc.filename}`}
                          className="text-foreground/40 flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/5"
                        >
                          <RefreshCcw size={15} />
                        </button>
                      )}
                    {canManageDocuments && (
                      <button
                        onClick={() => deleteDocument(doc.document_id, doc.filename)}
                        aria-label={`Delete ${doc.filename}`}
                        className="text-foreground/40 bg-danger/5 flex h-9 w-9 items-center justify-center rounded-lg"
                      >
                        <Trash2 size={15} />
                      </button>
                    )}
                  </div>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  {doc.quarantined ? (
                    <span className="theme-pill !bg-danger/10 !border-danger/20 !text-danger text-[10px]">
                      Quarantined
                    </span>
                  ) : (
                    <span
                      className={`theme-pill border px-2.5 py-1 text-[9px] font-black tracking-widest uppercase ${statusColors[doc.status] || "!text-foreground/40 !bg-foreground/5 !border-foreground/10"}`}
                    >
                      {doc.status}
                    </span>
                  )}
                  <span className="theme-pill !bg-primary/5 !border-primary/20 !text-primary/70 text-[10px]">
                    Yield: {Math.round((doc.extraction_coverage_score ?? 0) * 100)}%
                  </span>
                  <span className="text-foreground/40 ml-auto text-[10px] font-bold">
                    {new Date(doc.created_at).toLocaleDateString()}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </motion.div>
      ) : (
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}>
          <EmptyState
            icon={<FolderOpen size={48} className="text-primary opacity-20" />}
            title="Knowledge Base Empty"
            description="Start building your intelligence engine by uploading your first supported source file."
            action={
              <button
                onClick={() => setIsUploadOpen(true)}
                className="bg-primary text-primary-foreground shadow-primary/20 mt-4 flex h-10 items-center gap-2 rounded-xl px-6 text-sm font-bold shadow-lg transition hover:scale-105 active:scale-95"
              >
                <Plus size={16} className="stroke-[3]" />
                <span>Upload Document</span>
              </button>
            }
          />
        </motion.div>
      )}

      <UploadModal
        isOpen={isUploadOpen}
        onClose={() => setIsUploadOpen(false)}
        onSuccess={() => fetchDocuments(false)}
      />
      <BuiltInSourcesModal
        isOpen={isSourcesOpen}
        onClose={() => setIsSourcesOpen(false)}
        onSynced={() => fetchDocuments(false)}
      />

      <DocumentInspector
        isOpen={!!inspectorTarget}
        documentId={inspectorTarget?.id ?? null}
        documentName={inspectorTarget?.name ?? ""}
        onClose={() => setInspectorTarget(null)}
        onDeleted={() => {
          setDocuments((prev) => prev.filter((d) => d.document_id !== inspectorTarget?.id));
          setInspectorTarget(null);
        }}
      />

      <ConfirmationModal
        isOpen={pendingAction !== null}
        onClose={() => {
          if (!documentActionBusy) setPendingAction(null);
        }}
        onConfirm={executeDocumentAction}
        title={pendingAction?.type === "delete" ? "Delete document?" : "Re-ingest document?"}
        message={
          pendingAction?.type === "delete"
            ? `Are you sure you want to delete “${pendingAction.filename}”? This removes it from the workspace.`
            : `Re-ingest “${pendingAction?.filename ?? "this document"}”? Extraction and indexing will restart from the beginning.`
        }
        confirmLabel={pendingAction?.type === "delete" ? "Delete document" : "Re-ingest document"}
        variant={pendingAction?.type === "delete" ? "danger" : "warning"}
        loading={documentActionBusy}
      />

      {/* Raw Document Viewer Drawer */}
      {mounted &&
        typeof document !== "undefined" &&
        createPortal(
          <AnimatePresence>
            {rawViewerTarget && (
              <>
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  onClick={closeRawViewer}
                  className="documents-viewer-overlay fixed inset-0 z-[60] bg-black/60 backdrop-blur-sm"
                />
                <motion.div
                  ref={drawerRef}
                  initial={{ x: "100%" }}
                  animate={{ x: 0 }}
                  exit={{ x: "100%" }}
                  onMouseUp={handleTextSelection}
                  transition={{ type: "spring", damping: 30, stiffness: 300 }}
                  className="documents-viewer-drawer border-glass-border/30 bg-surface-0 !fixed !top-0 !right-0 !bottom-0 !left-auto !z-[70] !m-0 flex !h-[100svh] w-full flex-col overflow-hidden !rounded-none border-l shadow-[-20px_0_80px_rgba(0,0,0,0.5)] backdrop-blur-3xl sm:max-w-[75vw] xl:max-w-[50vw]"
                >
                  <AnimatePresence>
                    {selection && (
                      <motion.div
                        initial={{ opacity: 0, scale: 0.8, y: 10 }}
                        animate={{ opacity: 1, scale: 1, y: 0 }}
                        exit={{ opacity: 0, scale: 0.8, y: 10 }}
                        style={{
                          position: "fixed",
                          left: selection.x,
                          top: selection.y,
                          transform: "translateX(-50%) translateY(-100%)",
                          zIndex: 100,
                        }}
                        className="flex items-center gap-2"
                      >
                        <button
                          onClick={() => saveToNotes("selection", selection.text)}
                          className="bg-primary shadow-primary/20 flex items-center gap-2 rounded-full px-4 py-2 text-[10px] font-black tracking-widest text-white uppercase shadow-xl ring-4 ring-black/50 backdrop-blur-md transition-all hover:scale-105 active:scale-95"
                        >
                          <Plus size={14} className="stroke-[3]" />
                          <span>Add to Note</span>
                        </button>
                      </motion.div>
                    )}
                  </AnimatePresence>

                  <div className="border-glass-border/60 bg-surface-0/40 flex min-h-[84px] flex-wrap items-center justify-between gap-3 border-b px-6 py-4 backdrop-blur-xl">
                    <div className="flex min-w-0 items-center gap-4">
                      <div className="bg-primary shadow-primary/20 flex h-11 w-11 items-center justify-center rounded-2xl text-white shadow-lg">
                        <Eye size={22} className="stroke-[2.5]" />
                      </div>
                      <div>
                        <h3 className="text-foreground text-base font-black tracking-tight">
                          {rawViewerTarget.name}
                        </h3>
                        <div className="mt-1 flex items-center gap-1">
                          <button
                            onClick={() => setViewerMode("raw")}
                            className={`documents-view-mode inline-flex h-7 items-center rounded-md px-2 text-[9px] leading-none font-black tracking-widest whitespace-nowrap uppercase transition-all ${viewerMode === "raw" ? "documents-view-mode-active bg-primary text-white" : "bg-foreground/5 text-foreground/40 hover:bg-foreground/10"}`}
                          >
                            Source File
                          </button>
                          <button
                            onClick={() => setViewerMode("text")}
                            className={`documents-view-mode inline-flex h-7 items-center rounded-md px-2 text-[9px] leading-none font-black tracking-widest whitespace-nowrap uppercase transition-all ${viewerMode === "text" ? "documents-view-mode-active bg-primary text-white" : "bg-foreground/5 text-foreground/40 hover:bg-foreground/10"}`}
                          >
                            Intelligence View
                          </button>
                        </div>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <div className="bg-foreground/5 flex h-10 items-center rounded-xl p-1 backdrop-blur-sm">
                        <button
                          onClick={handlePasteSelection}
                          disabled={isRawLoading}
                          className="hover:bg-primary text-foreground/70 inline-flex h-8 items-center justify-center gap-2 rounded-lg px-3 text-[10px] leading-none font-black tracking-wider whitespace-nowrap uppercase transition-all hover:text-white disabled:opacity-50"
                          title="Paste copied text or save the selected Intelligence View text"
                        >
                          <Plus size={14} className="stroke-[2.5]" />
                          <span>Paste Selection</span>
                        </button>
                        <div className="bg-foreground/10 mx-1 h-4 w-px" />
                        <button
                          onClick={() => saveToNotes("full")}
                          disabled={isRawLoading}
                          className="hover:bg-primary text-foreground/70 inline-flex h-8 items-center justify-center gap-2 rounded-lg px-3 text-[10px] leading-none font-black tracking-wider whitespace-nowrap uppercase transition-all hover:text-white disabled:opacity-50"
                        >
                          {isRawLoading ? (
                            <AverQelLoader size={14} />
                          ) : (
                            <Database size={14} className="stroke-[2.5]" />
                          )}
                          <span>Save Full Doc</span>
                        </button>
                      </div>
                      <button
                        onClick={closeRawViewer}
                        className="bg-foreground/5 text-foreground/40 hover:text-danger hover:bg-danger/10 inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-all"
                      >
                        <X size={22} className="stroke-[2.5]" />
                      </button>
                    </div>
                  </div>
                  <div className="relative flex-1 overflow-hidden bg-white/5">
                    {isRawLoading ? (
                      <div className="flex h-full flex-col items-center justify-center gap-6 p-8 text-center">
                        <div className="border-primary/20 bg-primary/5 relative flex h-20 w-20 items-center justify-center rounded-full border">
                          <AverQelLoader size={48} className="text-primary/50" />
                          <Eye size={25} className="text-primary" />
                        </div>
                        <div className="w-full max-w-sm space-y-3">
                          <p className="text-foreground text-sm font-black tracking-wide">
                            Preparing secure preview
                          </p>
                          <div className="grid grid-cols-3 gap-2 text-[9px] font-black tracking-widest uppercase">
                            {[
                              ["secure", "Secure fetch"],
                              ["text", "Text index"],
                              ["ready", "Preview"],
                            ].map(([phase, label]) => (
                              <div
                                key={phase}
                                className={`rounded-lg border px-2 py-2 transition-colors ${
                                  rawLoadingPhase === phase
                                    ? "border-primary/40 bg-primary/10 text-primary"
                                    : "border-foreground/10 text-foreground/30"
                                }`}
                              >
                                <span
                                  className={`mx-auto mb-1 block h-1.5 w-1.5 rounded-full ${rawLoadingPhase === phase ? "bg-primary animate-pulse" : "bg-foreground/20"}`}
                                />
                                {label}
                              </div>
                            ))}
                          </div>
                          <p className="text-foreground/40 text-[10px] font-bold tracking-widest uppercase">
                            {rawLoadingPhase === "secure"
                              ? "Fetching original file securely"
                              : "Loading extracted text without reloading the page"}
                          </p>
                        </div>
                      </div>
                    ) : viewerMode === "raw" && (rawFileUrl || pagePreviewUrl) ? (
                      pagePreviewUrl ? (
                        <div className="flex h-full flex-col items-center gap-3 overflow-auto p-4">
                          <div className="border-foreground/10 bg-foreground/5 flex w-full shrink-0 items-center justify-between rounded-lg border px-3 py-2 text-xs">
                            <button
                              type="button"
                              disabled={pagePreviewLoading || pagePreviewNumber <= 1}
                              onClick={() => void loadPagePreview(pagePreviewNumber - 1)}
                              className="rounded-md px-3 py-1.5 disabled:opacity-40"
                            >
                              Previous
                            </button>
                            <span className="font-semibold">Page {pagePreviewNumber}</span>
                            <button
                              type="button"
                              disabled={pagePreviewLoading}
                              onClick={() => void loadPagePreview(pagePreviewNumber + 1)}
                              className="rounded-md px-3 py-1.5 disabled:opacity-40"
                            >
                              {pagePreviewLoading ? (
                                <>
                                  <AverQelLoader size={13} aria-hidden="true" /> Loading…
                                </>
                              ) : (
                                "Next"
                              )}
                            </button>
                          </div>
                          {/* Server-rendered PDF/Office page; never the source file itself. */}
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={pagePreviewUrl}
                            alt={`${rawViewerTarget.name} page ${pagePreviewNumber}`}
                            className="max-w-full rounded-lg object-contain shadow-lg"
                          />
                        </div>
                      ) : rawFileContentType?.startsWith("image/") ? (
                        <div className="flex h-full items-center justify-center overflow-auto p-8">
                          {/* Blob URLs cannot be optimized by Next Image. */}
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={rawFileUrl ?? ""}
                            alt={`Original ${rawViewerTarget.name}`}
                            className="max-h-full max-w-full object-contain"
                          />
                        </div>
                      ) : rawFileContentType?.includes("pdf") ? (
                        <iframe
                          src={rawFileUrl ?? ""}
                          className="h-full w-full border-none"
                          title="Original Document"
                        />
                      ) : (
                        <div className="flex h-full flex-col items-center justify-center gap-5 p-8 text-center">
                          <Database size={42} className="text-primary/40" />
                          <div>
                            <p className="text-foreground text-sm font-bold">
                              Source file is ready to download
                            </p>
                            <p className="text-foreground/40 mt-2 max-w-sm text-xs leading-relaxed">
                              This file type cannot be rendered safely in the browser. Download the
                              original file to open it with its native application.
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={downloadRawFile}
                            className="bg-primary text-primary-foreground rounded-xl px-5 py-3 text-xs font-black tracking-widest uppercase shadow-lg transition hover:brightness-110"
                          >
                            Download source file
                          </button>
                        </div>
                      )
                    ) : viewerMode === "text" && rawTextContent ? (
                      <div className="bg-surface-0 h-full min-h-0 overflow-auto px-6 py-6 sm:px-10 sm:py-10">
                        <div className="mx-auto h-full min-h-0 max-w-5xl">
                          <LibraryPreview
                            kind={libraryFileKind(rawViewerTarget.name, rawFileContentType ?? "")}
                            contentType={rawFileContentType ?? "text/plain"}
                            value={rawTextContent}
                            previewUrl={rawFileUrl}
                            sizeBytes={undefined}
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="flex h-full items-center justify-center">
                        <p className="text-foreground/30 text-xs font-bold tracking-widest uppercase">
                          No Intelligence View Available
                        </p>
                      </div>
                    )}
                  </div>
                </motion.div>

                <AnimatePresence>
                  {pasteDialogOpen && (
                    <motion.div
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      className="fixed inset-0 z-[90] flex items-center justify-center bg-slate-950/45 p-5 backdrop-blur-[2px] dark:bg-black/70"
                    >
                      <motion.form
                        initial={{ opacity: 0, y: 12, scale: 0.98 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={{ opacity: 0, y: 12, scale: 0.98 }}
                        onSubmit={(event) => {
                          event.preventDefault();
                          if (pasteDraft.trim()) void saveToNotes("selection", pasteDraft);
                        }}
                        className="bg-surface-0 border-glass-border w-full max-w-lg rounded-2xl border p-5 shadow-2xl"
                      >
                        <div className="mb-4 flex items-start justify-between gap-4">
                          <div>
                            <h4 className="text-foreground text-sm font-black">Paste selection</h4>
                            <p className="text-foreground/50 mt-1 text-xs">
                              Paste text here when the browser blocks direct clipboard access.
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => setPasteDialogOpen(false)}
                            className="text-foreground/40 hover:text-foreground rounded-lg p-1"
                            aria-label="Close paste dialog"
                          >
                            <X size={18} />
                          </button>
                        </div>
                        <textarea
                          autoFocus
                          value={pasteDraft}
                          onChange={(event) => setPasteDraft(event.target.value)}
                          placeholder="Paste copied text here..."
                          rows={8}
                          className="bg-foreground/[0.03] text-foreground placeholder:text-foreground/30 focus:border-primary/60 border-foreground/10 w-full resize-y rounded-xl border p-3 text-sm outline-none"
                        />
                        <div className="mt-4 flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setPasteDialogOpen(false)}
                            className="text-foreground/60 hover:text-foreground rounded-xl px-4 py-2 text-xs font-bold"
                          >
                            Cancel
                          </button>
                          <button
                            type="submit"
                            disabled={!pasteDraft.trim() || isRawLoading}
                            className="bg-primary text-primary-foreground rounded-xl px-4 py-2 text-xs font-black uppercase disabled:opacity-40"
                          >
                            Save to active note
                          </button>
                        </div>
                      </motion.form>
                    </motion.div>
                  )}
                </AnimatePresence>
              </>
            )}
          </AnimatePresence>,
          document.body,
        )}

      {mounted &&
        typeof document !== "undefined" &&
        showFormats &&
        createPortal(
          <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
            <div
              className="absolute inset-0 bg-black/60 backdrop-blur-sm"
              onClick={() => setShowFormats(false)}
            />
            <motion.div
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              className="bg-surface-0 border-glass-border relative max-h-[85vh] w-[min(96vw,64rem)] overflow-hidden rounded-3xl border p-5 shadow-2xl sm:p-8"
            >
              <div className="mb-6 flex items-center justify-between">
                <div>
                  <h3 className="text-foreground text-2xl font-extrabold tracking-tight">
                    Supported Formats
                  </h3>
                  <p className="text-foreground/40 mt-1 text-sm font-medium">
                    Native pipeline coverage coverage currently available.
                  </p>
                </div>
                <button
                  onClick={() => setShowFormats(false)}
                  className="bg-foreground/5 text-foreground/40 hover:text-foreground hover:bg-foreground/10 flex h-10 w-10 items-center justify-center rounded-xl transition-all"
                >
                  <X size={20} className="stroke-[2.5]" />
                </button>
              </div>

              <div className="border-glass-border bg-foreground/[0.01] max-h-[60vh] overflow-y-auto rounded-2xl border shadow-inner">
                <table className="w-full table-fixed border-collapse text-left">
                  <thead className="bg-surface-0/80 border-glass-border sticky top-0 z-10 border-b backdrop-blur-sm">
                    <tr className="text-foreground/40 text-[10px] font-bold tracking-[0.2em] uppercase">
                      <th className="w-[24%] px-3 py-3 sm:px-5 sm:py-4">Extension</th>
                      <th className="w-[28%] px-3 py-3 sm:px-5 sm:py-4">Category</th>
                      <th className="hidden w-[28%] px-3 py-3 sm:table-cell sm:px-5 sm:py-4">
                        Method
                      </th>
                      <th className="w-[48%] px-3 py-3 text-right sm:w-[20%] sm:px-5 sm:py-4">
                        Mode
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-glass-border divide-y">
                    {(supportedFormats?.items ?? []).map((item) => (
                      <tr
                        key={`${item.extension}-${item.extraction_method}`}
                        className="hover-yellow transition-colors"
                      >
                        <td className="text-primary truncate px-3 py-3 font-mono text-[12px] font-bold sm:px-5 sm:py-4 sm:text-[13px]">
                          {item.extension}
                        </td>
                        <td className="text-foreground/60 truncate px-3 py-3 text-[12px] font-medium sm:px-5 sm:py-4 sm:text-[13px]">
                          {item.category}
                        </td>
                        <td className="text-foreground/30 hidden truncate px-3 py-3 font-mono text-[11px] italic sm:table-cell sm:px-5 sm:py-4">
                          {item.extraction_method}
                        </td>
                        <td className="px-3 py-3 text-right sm:px-5 sm:py-4">
                          <span
                            className={`theme-pill ${
                              item.needs_conversion
                                ? "!text-warning !bg-warning/10 !border-warning/20"
                                : "!text-primary !bg-primary/10 !border-primary/20"
                            }`}
                          >
                            {item.needs_conversion ? "conversion" : "native"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </motion.div>
          </div>,
          document.body,
        )}
    </div>
  );
}
