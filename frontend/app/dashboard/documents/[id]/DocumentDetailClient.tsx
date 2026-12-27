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
} from "./_components/document-detail-shared";
import { useDocumentDetail } from "./_components/useDocumentDetail";

export default function DocumentDetailPage() {
  const {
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
  } = useDocumentDetail();

  if (loading) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center gap-4">
        <AverQelLoader size={48} className="text-primary animate-spin" />
        <p className="font-medium text-slate-500 italic">Resolving knowledge node...</p>
      </div>
    );
  }

  if (!doc) {
    return (
      <div className="flex h-[60vh] flex-col items-center justify-center gap-4">
        <AlertCircle size={48} className="text-red-500" />
        <p className="text-foreground text-xl font-bold">Document Not Found</p>
        <Link href="/dashboard/documents" prefetch={false} className="text-primary hover:underline">
          Return to list
        </Link>
      </div>
    );
  }

  return (
    <div className="documents-theme-scope space-y-8 pb-12">
      {pdfPreviewOverlay}
      <Link
        href="/dashboard/documents"
        prefetch={false}
        className="hover:text-foreground group mb-4 inline-flex items-center gap-2 text-slate-700 transition-colors dark:text-slate-400"
      >
        <ArrowLeft size={18} className="transition-transform group-hover:-translate-x-1" />
        <span className="text-sm font-semibold">Back to Documents</span>
      </Link>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-8 lg:col-span-2">
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            className="glass-card flex items-start gap-6 p-8"
          >
            <div className="bg-primary/10 text-primary flex h-16 w-16 items-center justify-center rounded-2xl">
              <FileText size={32} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="mb-2 flex items-center justify-between gap-4">
                <h1 className="text-foreground truncate text-3xl font-bold">{doc.filename}</h1>
                <div className="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    onClick={handleDownload}
                    disabled={downloading}
                    className="border-primary/20 bg-primary/5 text-primary hover:bg-primary/10 flex items-center gap-2 rounded-xl border px-4 py-2 text-sm font-bold transition disabled:opacity-60"
                  >
                    <Download size={16} className={downloading ? "animate-bounce" : ""} />
                    <span>{downloading ? "Downloading" : "Download"}</span>
                  </button>
                  <Link
                    href={`/dashboard/query?docId=${doc.document_id}`}
                    prefetch={false}
                    className="bg-primary text-primary-foreground flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-bold shadow-[0_12px_24px_rgba(var(--primary),0.2)] transition-all hover:shadow-[0_12px_32px_rgba(var(--primary),0.35)]"
                  >
                    <Search size={16} />
                    <span>Ask Questions</span>
                  </Link>
                </div>
              </div>
              <div className="flex gap-4 text-sm font-medium text-slate-700 dark:text-slate-400">
                <span className="flex items-center gap-1.5">
                  <Clock size={14} /> {new Date(doc.created_at).toLocaleString()}
                </span>
                <span className="flex items-center gap-1.5 text-[10px] font-bold tracking-wider uppercase">
                  <Database size={14} /> {doc.content_type.split("/")[1]}
                </span>
                <span className="flex items-center gap-1.5">
                  <Shield size={14} /> {formatBytes(doc.size_bytes)}
                </span>
              </div>
            </div>
          </motion.div>

          <div className="space-y-6">
            <h2 className="text-foreground text-xl font-bold">Ingestion Pipeline</h2>
            <div className="glass-card p-10">
              <div className="relative flex justify-between">
                {/* Background Track */}
                <div className="absolute top-[21px] left-0 z-0 h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800/80" />

                {/* Active Progress Track */}
                <div
                  className="absolute top-[21px] left-0 z-0 h-1.5 rounded-full bg-gradient-to-r from-teal-500 to-emerald-500 shadow-[0_0_12px_rgba(16,185,129,0.45)] transition-all duration-1000"
                  style={{
                    width: `${Math.max(0, (boundedStepIndex / (steps.length - 1)) * 100)}%`,
                  }}
                />

                {steps.map((step, idx) => {
                  const isCompleted = idx < boundedStepIndex || normalizedStatus === "indexed";
                  const isActive =
                    idx === boundedStepIndex && normalizedStatus !== "indexed" && !isFailed;

                  return (
                    <button
                      key={step.id}
                      type="button"
                      onClick={() =>
                        step.id === "security" && setShowSecurityVerification((open) => !open)
                      }
                      className={`group relative z-10 flex flex-col items-center ${step.id === "security" ? "cursor-pointer" : "cursor-default"}`}
                      aria-expanded={step.id === "security" ? showSecurityVerification : undefined}
                    >
                      <div className="relative">
                        {/* Pulse Ring for Active Node */}
                        {isActive && (
                          <div className="pointer-events-none absolute inset-[-4px] animate-[ping_1.8s_ease-in-out_infinite] rounded-xl border border-emerald-400/50" />
                        )}
                        <div
                          className={`relative z-10 flex h-11 w-11 items-center justify-center rounded-xl border transition-all duration-500 ${
                            isCompleted
                              ? "border-none bg-gradient-to-br from-teal-500 to-emerald-600 text-white shadow-[0_4px_14px_rgba(13,148,136,0.3)]"
                              : isActive
                                ? "scale-110 border-2 border-emerald-600 bg-white text-emerald-700 shadow-[0_0_24px_rgba(16,185,129,0.35)] dark:border-emerald-500 dark:bg-[#101512] dark:text-emerald-400 dark:shadow-[0_0_20px_rgba(16,185,129,0.45)]"
                                : "border-slate-300 bg-slate-50 text-slate-500 dark:border-slate-800 dark:bg-slate-900/30 dark:text-slate-600"
                          } `}
                        >
                          {isCompleted ? (
                            <CheckCircle2 size={16} className="stroke-[2.5]" />
                          ) : (
                            step.icon
                          )}
                        </div>
                      </div>
                      <span
                        className={`mt-4 text-[10px] tracking-[0.16em] uppercase transition-colors ${
                          isCompleted
                            ? "font-bold text-slate-800 dark:text-slate-200"
                            : isActive
                              ? "font-extrabold text-emerald-700 dark:text-emerald-400"
                              : "font-medium text-slate-500 dark:text-slate-600"
                        }`}
                      >
                        {step.label}
                      </span>
                    </button>
                  );
                })}
              </div>

              {/* Progress Console */}
              <div className="mt-12 space-y-4 rounded-2xl border border-slate-200 bg-slate-50/70 p-6 dark:border-slate-800/80 dark:bg-black/10">
                <div className="flex items-center justify-between text-[11px] font-bold tracking-[0.2em] uppercase">
                  <div className="flex items-center gap-2">
                    {!isFailed && normalizedStatus !== "indexed" && (
                      <span className="h-2 w-2 animate-ping rounded-full bg-emerald-500" />
                    )}
                    <span className="text-slate-500">Current Phase:</span>
                    <span
                      className={`font-black ${isFailed ? "text-red-600" : "text-emerald-750 dark:text-emerald-400"}`}
                    >
                      {isFailed ? "FAILED" : activePipelineStatus.replace("_", " ")}
                    </span>
                  </div>
                  <span className="font-black text-teal-800 tabular-nums dark:text-teal-300">
                    {overallProgress}%
                  </span>
                </div>
                <div className="relative h-3 overflow-hidden rounded-full bg-slate-200/60 p-[2px] shadow-inner dark:bg-slate-800/80">
                  <div
                    className="relative h-full overflow-hidden rounded-full bg-gradient-to-r from-teal-500 via-emerald-400 to-emerald-500 transition-all duration-700"
                    style={{
                      width: `${overallProgress}%`,
                      boxShadow: "0 0 10px rgba(16, 185, 129, 0.3)",
                    }}
                  >
                    {/* Shimmer overlay */}
                    {!isFailed && overallProgress < 100 && <div className="progress-bar-shimmer" />}
                  </div>
                </div>
              </div>

              {showSecurityVerification ? (
                <motion.div
                  initial={{ opacity: 0, y: -8 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="mt-5 rounded-2xl border border-emerald-500/25 bg-emerald-500/[0.05] p-5"
                >
                  <div className="mb-4 flex items-center justify-between gap-3">
                    <p className="flex items-center gap-2 text-[10px] font-black tracking-[0.2em] text-emerald-800 uppercase dark:text-emerald-300">
                      <ShieldCheck size={15} /> Security verification
                    </p>
                    <span className="rounded-md border border-emerald-500/25 bg-emerald-500/10 px-2 py-1 text-[9px] font-black tracking-wider text-emerald-700 uppercase dark:text-emerald-300">
                      {status?.security_scan_result === "passed" ? "Passed" : "Record unavailable"}
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
                    <div>
                      <p className="text-foreground/45 text-[9px] font-black tracking-wider uppercase">
                        Document scan
                      </p>
                      <p className="text-foreground mt-1 font-bold">
                        {status?.security_scan_result === "passed"
                          ? "Malware scan passed"
                          : "No persisted receipt"}
                      </p>
                    </div>
                    <div>
                      <p className="text-foreground/45 text-[9px] font-black tracking-wider uppercase">
                        Verified at
                      </p>
                      <p className="text-foreground mt-1 font-bold">
                        {status?.security_scanned_at
                          ? new Date(status.security_scanned_at).toLocaleString()
                          : "Not recorded"}
                      </p>
                    </div>
                    <div>
                      <p className="text-foreground/45 text-[9px] font-black tracking-wider uppercase">
                        Enforcement
                      </p>
                      <p className="text-foreground mt-1 font-bold">
                        {status?.security_scan_required
                          ? "Required / fail closed"
                          : "Configured policy"}
                      </p>
                    </div>
                  </div>
                  <p className="text-foreground/55 mt-4 text-[10px] leading-relaxed">
                    Every accepted upload passes the security gate before private storage and
                    indexing. Existing files without a stored receipt are not retroactively labelled
                    verified.
                  </p>
                </motion.div>
              ) : null}

              {isFailed && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  className="mt-12 flex items-start gap-4 rounded-2xl border border-red-500/10 bg-red-500/5 p-6"
                >
                  <AlertCircle className="shrink-0 text-red-500" size={24} />
                  <div>
                    <p className="mb-1 font-bold text-red-500">Ingest Failure</p>
                    <p className="text-sm text-red-500/70">
                      {status?.last_error_message ||
                        "An unexpected error occurred during processing."}
                    </p>
                    {status?.attempt_count && (
                      <p className="mt-2 text-[10px] font-bold text-red-500/40 uppercase">
                        Failed after {status.attempt_count} attempts
                      </p>
                    )}
                  </div>
                </motion.div>
              )}

              {status?.recovery_available && (
                <motion.div
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  className="mt-5 rounded-2xl border border-amber-500/25 bg-amber-500/[0.06] p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div>
                      <p className="flex items-center gap-2 text-sm font-black text-amber-800 dark:text-amber-300">
                        <Clock size={16} /> Checkpoint recovery available
                      </p>
                      <p className="text-foreground/60 mt-1 text-xs">
                        {status.recovery_reason} {status.embedded_chunk_count} of{" "}
                        {status.total_chunk_count} chunks committed; {status.remaining_chunk_count}{" "}
                        remain.
                      </p>
                      {status.last_checkpoint_at && (
                        <p className="text-foreground/45 mt-2 text-[10px] font-bold tracking-wide uppercase">
                          Last checkpoint {new Date(status.last_checkpoint_at).toLocaleString()}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={handleResume}
                      disabled={resuming}
                      className="inline-flex items-center gap-2 rounded-xl bg-amber-600 px-4 py-2 text-xs font-black text-white transition hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {resuming ? (
                        <AverQelLoader size={15} className="animate-spin" />
                      ) : (
                        <RotateCcw size={15} />
                      )}
                      {resuming ? "Resuming..." : "Resume from checkpoint"}
                    </button>
                  </div>
                </motion.div>
              )}
            </div>
          </div>

          <div className="space-y-6">
            <h2 className="text-foreground flex items-center gap-2 text-xl font-bold">
              <Database size={20} className="text-primary" />
              Content Preview
            </h2>
            <div className="glass-card overflow-hidden">
              <div className="bg-foreground/[0.04] border-glass-border/60 flex items-center justify-between border-b px-8 py-3 dark:bg-white/5">
                <div className="flex gap-6">
                  <button
                    onClick={() => setViewMode("reader")}
                    className={`pb-1 text-[10px] font-black tracking-widest uppercase transition-all ${
                      viewMode === "reader"
                        ? "text-primary border-primary border-b-2"
                        : "text-foreground/40 hover:text-foreground"
                    }`}
                  >
                    Reader Mode
                  </button>
                  <button
                    onClick={() => setViewMode("technical")}
                    className={`pb-1 text-[10px] font-black tracking-widest uppercase transition-all ${
                      viewMode === "technical"
                        ? "text-primary border-primary border-b-2"
                        : "text-foreground/40 hover:text-foreground"
                    }`}
                  >
                    Technical Fragments
                  </button>
                </div>
                <div className="flex items-center gap-3">
                  {doc.extraction_ocr_used ? (
                    <span className="border-primary/25 bg-primary/10 text-primary rounded-md border px-2 py-1 text-[9px] font-black tracking-wider uppercase">
                      OCR extracted
                    </span>
                  ) : null}
                  <div className="text-foreground/30 text-[10px] font-bold tracking-wider uppercase">
                    {viewMode === "reader"
                      ? fullText?.length
                        ? `${Math.ceil(fullText.length / 5)} words`
                        : "Reading..."
                      : `${chunks.length} fragments`}
                  </div>
                </div>
              </div>
              <div
                className="custom-scrollbar relative max-h-[600px] overflow-y-auto p-12"
                onMouseUp={handleTextSelection}
              >
                {viewMode === "reader" ? (
                  fullText ? (
                    <div className="prose prose-lg prose-slate dark:prose-invert max-w-none">
                      <div className="text-foreground/90 selection:bg-primary/30 selection:text-primary-foreground font-serif text-[19px] leading-[1.8] tracking-tight whitespace-pre-wrap">
                        {cleanText(fullText)}
                      </div>
                    </div>
                  ) : (
                    <div className="flex flex-col items-center gap-4 py-24">
                      {fullTextLoading ? (
                        <AverQelLoader size={32} className="text-primary/20 animate-spin" />
                      ) : (
                        <AlertCircle size={32} className="text-foreground/20" />
                      )}
                      <p className="text-foreground/30 text-[10px] font-bold tracking-widest uppercase">
                        {fullTextLoading
                          ? "Loading document text without blocking the page"
                          : "No extracted text available"}
                      </p>
                    </div>
                  )
                ) : (
                  <div className="space-y-6">
                    {chunks.length > 0 ? (
                      chunks.map((chunk) => (
                        <div
                          key={chunk.chunk_index}
                          id={`fragment-${chunk.chunk_index}`}
                          className="border-primary/30 relative border-l pl-6"
                        >
                          <div className="bg-primary absolute top-0 left-[-5px] h-2.5 w-2.5 rounded-full shadow-[0_0_8px_rgba(var(--primary),0.5)]" />
                          <div className="mb-3 flex items-center justify-between">
                            <div className="flex min-w-0 items-center gap-2">
                              <p className="text-primary text-[10px] font-bold tracking-[0.2em] uppercase">
                                Fragment {chunk.chunk_index + 1}
                              </p>
                              {typeof chunk.metadata?.mode === "string" ? (
                                <span className="text-foreground/55 bg-foreground/[0.05] rounded px-1.5 py-0.5 text-[8px] font-black tracking-wider uppercase">
                                  {chunk.metadata.mode}
                                </span>
                              ) : null}
                              {typeof chunk.metadata?.page_number === "number" ? (
                                <span className="text-foreground/45 text-[9px] font-bold tabular-nums">
                                  Page {chunk.metadata.page_number}
                                </span>
                              ) : null}
                            </div>
                            <button
                              onClick={() => handleSendToNote(chunk.content)}
                              className="bg-primary/10 text-primary hover:bg-primary flex items-center gap-2 rounded-lg px-3 py-1 text-[9px] font-bold tracking-widest uppercase transition-all hover:text-white"
                            >
                              <Sparkles size={12} />
                              Send to Note
                            </button>
                          </div>
                          <p className="text-foreground/82 font-mono text-sm leading-relaxed whitespace-pre-wrap">
                            {chunk.content}
                          </p>
                        </div>
                      ))
                    ) : (
                      <div className="py-12 text-center">
                        <p className="text-sm text-slate-500 italic">No fragments available.</p>
                      </div>
                    )}
                  </div>
                )}

                {/* Floating Selection Bubble */}
                <AnimatePresence>
                  {selection && (
                    <motion.div
                      initial={{ opacity: 0, scale: 0.9, y: 10 }}
                      animate={{ opacity: 1, scale: 1, y: 0 }}
                      exit={{ opacity: 0, scale: 0.9, y: 10 }}
                      style={{
                        position: "fixed",
                        left: selection.x,
                        top: selection.y,
                        transform: "translateX(-50%)",
                      }}
                      className="z-[100]"
                    >
                      <button
                        onClick={() => {
                          handleSendToNote(selection.text);
                          setSelection(null);
                        }}
                        className="bg-primary text-primary-foreground flex items-center gap-2 rounded-full px-4 py-2 text-xs font-black tracking-widest uppercase shadow-2xl transition-all hover:scale-105 active:scale-95"
                      >
                        <Sparkles size={14} />
                        Add to Note
                      </button>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
              <div className="border-glass-border/60 bg-primary/5 flex flex-col items-center gap-3 border-t p-4">
                <p className="text-primary mb-1 text-[10px] font-bold tracking-[0.2em] uppercase">
                  Viewing {chunks.length} of {totalChunks || chunks.length} knowledge fragments
                </p>
                {hasMoreChunks ? (
                  <button
                    type="button"
                    onClick={handleLoadMoreChunks}
                    disabled={loadingMoreChunks}
                    className="border-primary/20 bg-primary/10 text-primary hover:bg-primary/15 inline-flex items-center gap-2 rounded-full border px-4 py-2 text-xs font-bold tracking-[0.2em] uppercase transition disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {loadingMoreChunks ? (
                      <AverQelLoader size={14} className="animate-spin" />
                    ) : (
                      <ChevronsDown size={14} />
                    )}
                    Load more chunks
                  </button>
                ) : null}
              </div>
            </div>
          </div>
        </div>

        <div className="space-y-8">
          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 flex items-center gap-2 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              <Tag size={16} className="text-primary" /> Classification history
            </h3>
            {classificationHistory.length ? (
              <div className="space-y-2">
                {classificationHistory.map((item) => (
                  <div key={item.id} className="theme-chip rounded-xl p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-bold">{item.rule_name}</span>
                      <span className="text-muted-foreground text-[10px]">
                        {item.source} · {item.status}
                      </span>
                    </div>
                    <p className="text-muted-foreground mt-1 text-[10px]">
                      {Object.entries(item.actions)
                        .filter(([, changed]) => changed)
                        .map(([action]) => action.replaceAll("_", " "))
                        .join(" · ") || "Matched; no new assignment was needed"}
                    </p>
                    {item.error_message ? (
                      <p className="text-danger mt-1 text-[10px]">{item.error_message}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-foreground/50 text-xs">
                No classification rules have matched this document.
              </p>
            )}
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 flex items-center gap-2 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              <Brain size={16} className="text-primary" /> Document actions
            </h3>
            <div className="flex flex-wrap gap-2">
              <div className="relative z-20">
                <button
                  ref={aiActionButtonRef}
                  type="button"
                  aria-haspopup="listbox"
                  aria-expanded={aiActionMenuOpen}
                  onClick={() => setAiActionMenuOpen((open) => !open)}
                  className="theme-input flex min-w-40 items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-xs"
                >
                  <span>
                    {
                      {
                        summarize: "Summarize",
                        extract: "Extract facts",
                        faqs: "Generate FAQs",
                        compare: "Compare versions",
                      }[aiAction]
                    }
                  </span>
                  <ChevronRight
                    size={14}
                    className={`transition-transform ${aiActionMenuOpen ? "rotate-90" : ""}`}
                  />
                </button>
                {aiActionMenuOpen ? (
                  <div
                    role="listbox"
                    aria-label="Document action"
                    className="border-glass-border bg-background absolute top-[calc(100%+0.4rem)] left-0 z-50 min-w-full overflow-hidden rounded-xl border p-1 shadow-2xl"
                  >
                    {(["summarize", "extract", "faqs", "compare"] as const).map((action) => (
                      <button
                        key={action}
                        type="button"
                        role="option"
                        aria-selected={aiAction === action}
                        onClick={() => {
                          setAiAction(action);
                          setAiActionMenuOpen(false);
                        }}
                        className={`block w-full rounded-lg px-3 py-2 text-left text-xs font-bold ${aiAction === action ? "bg-primary text-primary-foreground" : "text-foreground hover:bg-primary/10"}`}
                      >
                        {
                          {
                            summarize: "Summarize",
                            extract: "Extract facts",
                            faqs: "Generate FAQs",
                            compare: "Compare versions",
                          }[action]
                        }
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => void runAiAction()}
                disabled={aiBusy}
                className="bg-primary text-primary-foreground rounded-xl px-4 py-2 text-xs font-bold transition hover:brightness-110 disabled:opacity-50"
              >
                {aiBusy ? "Working..." : "Run grounded action"}
              </button>
            </div>
            {aiAnswer ? (
              <>
                <pre className="theme-code-surface max-h-52 overflow-auto rounded-xl p-3 text-xs leading-relaxed whitespace-pre-wrap">
                  {aiAnswer}
                </pre>
                {aiCitations.length ? (
                  <div className="flex flex-wrap gap-2">
                    {aiCitations.map((citation, index) => (
                      <button
                        key={`${String(citation.chunk_id ?? citation.id ?? index)}`}
                        type="button"
                        onClick={() => {
                          const page = Number(citation.page_number ?? citation.page ?? 0);
                          const chunk = Number(citation.chunk_index ?? -1);
                          if (page > 0) {
                            setPreviewPage(page);
                            setPreviewScale(1);
                          } else if (chunk >= 0)
                            document
                              .getElementById(`fragment-${chunk}`)
                              ?.scrollIntoView({ behavior: "smooth", block: "center" });
                        }}
                        className="theme-pill px-2.5 py-1.5 text-[10px] font-bold"
                      >
                        Source {index + 1}
                        {citation.page_number ? ` · p.${citation.page_number}` : ""}
                      </button>
                    ))}
                  </div>
                ) : null}
              </>
            ) : (
              <p className="text-foreground/50 text-xs">
                Actions use indexed document content and return grounded citations through the
                existing query pipeline.
              </p>
            )}
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 flex items-center gap-2 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              <Database size={16} className="text-primary" /> Quality diagnostics
            </h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="theme-chip min-w-0 rounded-xl p-3.5">
                <p className="text-foreground/55 text-[10px] font-black tracking-wider uppercase">
                  Coverage
                </p>
                <p className="text-foreground mt-1 text-sm font-black">
                  {quality?.extraction_coverage_score == null
                    ? "Not measured"
                    : `${Math.round(quality.extraction_coverage_score * 100)}%`}
                </p>
              </div>
              <div className="theme-chip min-w-0 rounded-xl p-3.5">
                <p className="text-foreground/55 text-[10px] font-black tracking-wider uppercase">
                  Chunks
                </p>
                <p className="text-foreground mt-1 text-sm font-black">
                  {quality?.total_chunks ?? "—"}
                </p>
              </div>
              <div className="theme-chip min-w-0 rounded-xl p-3.5">
                <p className="text-foreground/55 text-[10px] font-black tracking-wider uppercase">
                  OCR
                </p>
                <p className="text-foreground mt-1 text-sm font-black">
                  {quality?.ocr_used ? "Used" : "Not used"}
                </p>
              </div>
              <div className="theme-chip min-w-0 rounded-xl p-3.5">
                <p className="text-foreground/55 text-[10px] font-black tracking-wider uppercase">
                  Page gaps
                </p>
                <p className="text-foreground mt-1 text-sm font-black">
                  {quality?.missing_page_numbers.length ?? 0}
                </p>
              </div>
            </div>
            {quality?.warnings.length ? (
              <p className="rounded-xl border border-amber-300/50 bg-amber-50/70 p-3 text-xs text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
                {quality.warnings.join(" · ")}
              </p>
            ) : null}
            {Object.keys(thumbnailUrls).length ? (
              <div className="overflow-x-auto">
                <div className="flex gap-3 pb-2">
                  {Object.entries(thumbnailUrls).map(([page, url]) => (
                    <button
                      key={page}
                      type="button"
                      onClick={() => {
                        setPreviewPage(Number(page));
                        setPreviewScale(1);
                      }}
                      className="group shrink-0"
                    >
                      <img
                        src={url}
                        alt={`Page ${page} thumbnail`}
                        className="border-primary/15 group-hover:border-primary h-24 w-16 rounded-lg border object-cover transition group-hover:shadow-lg"
                      />
                      <span className="text-foreground/50 mt-1 block text-center text-[9px] font-bold">
                        Page {page}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {previewPage !== null ? (
              <div
                className="border-glass-border bg-background/80 fixed inset-0 z-50 flex items-center justify-center border p-4 backdrop-blur-md"
                role="dialog"
                aria-label={`PDF page ${previewPage} preview`}
              >
                <div className="theme-panel relative flex max-h-[95vh] max-w-5xl flex-col overflow-hidden rounded-2xl p-3 shadow-2xl">
                  <div className="flex items-center justify-between gap-3 pb-3">
                    <p className="text-foreground text-xs font-bold tracking-widest uppercase">
                      Page {previewPage}
                    </p>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => setPreviewScale((value) => Math.max(0.5, value - 0.25))}
                        className="theme-pill p-2"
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
                        className="theme-pill p-2"
                        aria-label="Zoom in"
                      >
                        <ZoomIn size={15} />
                      </button>
                      <button
                        type="button"
                        onClick={() => setPreviewPage(null)}
                        className="theme-pill p-2"
                        aria-label="Close preview"
                      >
                        <X size={15} />
                      </button>
                    </div>
                  </div>
                  <div className="max-h-[82vh] overflow-auto rounded-xl bg-black/10 p-3 text-center">
                    <img
                      src={thumbnailUrls[previewPage]}
                      alt={`PDF page ${previewPage}`}
                      style={{ transform: `scale(${previewScale})`, transformOrigin: "top center" }}
                      className="mx-auto max-w-none rounded-lg shadow-lg transition-transform"
                    />
                  </div>
                </div>
              </div>
            ) : null}
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 flex items-center gap-2 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              <MessageSquare size={16} className="text-primary" /> Comments
            </h3>
            <div className="space-y-3">
              {comments.map((comment) => (
                <div key={comment.id} className="theme-chip flex items-start gap-3 rounded-xl p-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-foreground/80 text-xs">{comment.content}</p>
                    <p className="text-foreground/40 mt-1 text-[10px]">
                      {new Date(comment.created_at).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <button
                      type="button"
                      onClick={() => void updateComment(comment)}
                      title="Edit comment"
                      className="text-foreground/40 hover:bg-primary/10 hover:text-primary rounded-lg p-1.5 transition"
                    >
                      <Pencil size={13} />
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteComment(comment.id)}
                      title="Delete comment"
                      className="text-foreground/40 rounded-lg p-1.5 transition hover:bg-red-500/10 hover:text-red-500"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
              {!comments.length ? (
                <p className="text-foreground/50 text-xs">No comments yet.</p>
              ) : null}
              <div className="flex gap-2">
                <input
                  value={commentDraft}
                  onChange={(event) => setCommentDraft(event.target.value)}
                  placeholder="Comment — mention a tenant user with @user-id"
                  className="theme-input min-w-0 flex-1 rounded-xl px-3 py-2 text-xs"
                  maxLength={5000}
                />
                <button
                  type="button"
                  onClick={() => void addComment()}
                  disabled={commentBusy || !commentDraft.trim()}
                  className="bg-primary text-primary-foreground rounded-xl px-4 py-2 text-xs font-bold disabled:opacity-50"
                >
                  {commentBusy ? "Saving" : "Post"}
                </button>
              </div>
            </div>
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              Extraction Quality
            </h3>
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="dark:border-primary/30 dark:bg-primary/10 dark:text-primary rounded-md border border-teal-300 bg-teal-50/70 px-2 py-1 text-[10px] font-bold tracking-wider text-teal-900 uppercase">
                  Coverage {Math.round((doc.extraction_coverage_score ?? 0) * 100)}%
                </span>
                {doc.extraction_ocr_used ? (
                  <span className="rounded-md border border-orange-300 bg-orange-50/70 px-2 py-1 text-[10px] font-bold tracking-wider text-orange-900 uppercase dark:border-orange-500/30 dark:bg-orange-500/10 dark:text-orange-300">
                    OCR used
                  </span>
                ) : null}
                {doc.extraction_vision_used ? (
                  <span className="rounded-md border border-violet-300 bg-violet-50/70 px-2 py-1 text-[10px] font-bold tracking-wider text-violet-900 uppercase dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-300">
                    Vision used
                  </span>
                ) : null}
              </div>
              <p className="font-mono text-xs text-slate-700 dark:text-slate-400">
                Method:{" "}
                <span className="text-foreground font-bold">{doc.extraction_method || "n/a"}</span>
              </p>
              <p className="font-mono text-xs text-slate-700 dark:text-slate-400">
                Embeddings:{" "}
                <span className="text-foreground font-bold">
                  {status?.embedding_provider || "pending"} / {status?.embedding_model || "pending"}
                </span>
              </p>
              {doc.extraction_warnings?.length ? (
                <div className="rounded-xl border border-amber-300 bg-amber-50/90 p-3 dark:border-amber-500/20 dark:bg-amber-500/10">
                  <p className="mb-2 text-[10px] font-bold tracking-wider text-amber-950 uppercase dark:text-amber-300">
                    Extraction Warnings
                  </p>
                  <ul className="space-y-1">
                    {doc.extraction_warnings.map((warning) => (
                      <li
                        key={warning}
                        className="block min-w-0 font-mono text-xs break-all whitespace-normal text-[#78350f] dark:text-amber-200"
                      >
                        {warning}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              Security & Integrity
            </h3>

            <div className="space-y-4">
              <div>
                <p className="mb-1.5 text-[10px] font-bold text-slate-600 uppercase">
                  SHA256 Fingerprint
                </p>
                <code className="theme-code-surface text-foreground/72 block rounded-xl p-3 font-mono text-[11px] leading-relaxed break-all">
                  {doc.sha256_hash}
                </code>
              </div>

              <div className="grid grid-cols-2 gap-4 pt-2">
                <div>
                  <p className="mb-1.5 text-[10px] font-bold text-slate-600 uppercase">UUID</p>
                  <p className="text-foreground font-mono text-xs">
                    {doc.document_id.split("-")[0]}...
                  </p>
                </div>
                <div>
                  <p className="mb-1.5 text-[10px] font-bold text-slate-600 uppercase">
                    Tenant Isolation
                  </p>
                  <p className="flex items-center gap-1 text-xs font-bold text-green-500">
                    <Shield size={12} /> Secure
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div className="glass-card space-y-6 p-6">
            <h3 className="text-foreground border-glass-border/60 border-b pb-4 text-sm font-bold tracking-widest uppercase">
              Version History
            </h3>
            <div className="border-primary/15 bg-primary/[0.03] rounded-xl border p-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="flex items-center gap-2 text-xs font-bold">
                  <Link2 size={14} className="text-primary" /> Secure share link
                </p>
                <button
                  type="button"
                  onClick={() => void createShareLink()}
                  disabled={shareBusy}
                  className="bg-primary text-primary-foreground rounded-lg px-3 py-2 text-[10px] font-bold disabled:opacity-50"
                >
                  {shareBusy ? "Creating..." : "Create 24h link"}
                </button>
              </div>
              {shareLink ? (
                <div className="mt-3 flex gap-2">
                  <code className="theme-code-surface min-w-0 flex-1 truncate rounded-lg p-2 text-[10px]">{`${window.location.origin}/share/${shareLink.id}?token=${encodeURIComponent(shareLink.token)}`}</code>
                  <button
                    type="button"
                    onClick={() =>
                      void navigator.clipboard?.writeText(
                        `${window.location.origin}/share/${shareLink.id}?token=${encodeURIComponent(shareLink.token)}`,
                      )
                    }
                    className="border-primary/20 text-primary rounded-lg border px-3 text-[10px] font-bold"
                  >
                    Copy
                  </button>
                </div>
              ) : null}
            </div>
            <div className="space-y-4">
              {versions.length > 1 ? (
                <div className="space-y-3">
                  {versions.map((v) => (
                    <div
                      key={v.document_id}
                      className={`flex items-center gap-2 rounded-xl border p-3 transition-all ${v.document_id === id ? "border-primary/30 bg-primary/10 text-primary" : "theme-chip text-slate-700 dark:text-slate-400"}`}
                    >
                      <Link
                        href={`/dashboard/documents/${v.document_id}`}
                        prefetch={false}
                        className="flex min-w-0 flex-1 items-center gap-3"
                      >
                        <div className="flex items-center gap-3">
                          <div
                            className={`h-2 w-2 rounded-full ${v.status === "indexed" ? "bg-green-500" : "bg-yellow-500"}`}
                          />
                          <div>
                            <p className="text-xs font-bold tracking-wider uppercase">
                              v{v.version}
                            </p>
                            <p className="font-mono text-[10px] opacity-60">
                              {new Date(v.created_at).toLocaleDateString()}
                            </p>
                          </div>
                        </div>
                        <ChevronRight size={14} />
                      </Link>
                      {v.document_id !== id && (
                        <>
                          <button
                            type="button"
                            onClick={() => void compareVersion(v.document_id)}
                            title="Compare version"
                            className="text-foreground/50 hover:bg-primary/10 hover:text-primary rounded-lg p-2 transition"
                          >
                            <GitCompare size={14} />
                          </button>
                          <button
                            type="button"
                            onClick={() => void restoreVersion(v.document_id)}
                            disabled={restoringVersion === v.document_id}
                            title="Restore version"
                            className="text-foreground/50 rounded-lg p-2 transition hover:bg-emerald-500/10 hover:text-emerald-600 disabled:opacity-50"
                          >
                            {restoringVersion === v.document_id ? (
                              <AverQelLoader size={14} />
                            ) : (
                              <RotateCcw size={14} />
                            )}
                          </button>
                        </>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-700 italic dark:text-slate-400">
                  No other versions detected.
                </p>
              )}
              <div className="pt-2">
                <p className="text-[10px] leading-relaxed text-slate-700 italic dark:text-slate-500">
                  * New versions are automatically tracked when uploading a document with the same
                  filename but modified content.
                </p>
              </div>
              {versionDiff && (
                <div className="border-primary/20 bg-primary/[0.04] mt-4 rounded-xl border p-4">
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <p className="text-xs font-black tracking-wider uppercase">
                      v{versionDiff.from_version} → v{versionDiff.to_version}
                    </p>
                    <button
                      type="button"
                      onClick={() => setVersionDiff(null)}
                      className="text-foreground/50 hover:text-primary text-xs"
                    >
                      Close
                    </button>
                  </div>
                  <pre className="text-foreground/70 max-h-64 overflow-auto text-[10px] leading-relaxed whitespace-pre-wrap">
                    {versionDiff.changed
                      ? versionDiff.unified_diff ||
                        "Content changed, but no line diff was generated."
                      : "No content changes."}
                  </pre>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
