"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import {
  AlertCircle,
  History,
  Settings2,
  Check,
  ChevronDown,
  X,
  Sparkles,
  Brain,
  Hash,
  MessageSquareDashed,
  PanelRight,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import toast from "react-hot-toast";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";

import ChatSidebar from "@/app/components/dashboard/ChatSidebar";
import BtwSidePanel from "@/app/components/ui/navigation/BtwSidePanel";
import PDFPreviewModal from "@/app/dashboard/query/_components/panels/PDFPreviewModal";
import ConfirmationModal from "@/app/components/ui/overlays/ConfirmationModal";
import { useAuth } from "@/app/context/AuthContext";
import { fetchWithAuth } from "@/lib/api";
import type { LocalOnnxStatusResponse } from "@/lib/domain/providers-api";
import {
  installLocalOnnxModel,
  listProviders,
  listProviderModels,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/domain/providers-api";

import { useQueryStream } from "../_hooks/useQueryStream";
import { initialQueryThreadState, queryThreadReducer } from "../_lib/query-thread-reducer";
import { resolveLatestEditableMessageId } from "../_lib/edit-target";
import { type QueryHistoryMessage } from "../_lib/stream-protocol";
import QuerySidePanel from "./panels/QuerySidePanel";
import {
  addExistingQueryDocument,
  addQueryFiles,
  clearQueryDraftFiles,
  getQueryUploadsSnapshot,
  QUERY_DRAFT_ID,
  removeQueryFile,
  retryQueryFile,
  subscribeQueryUploads,
} from "../_lib/query-uploads";
import { MAX_QUERY_ATTACHMENTS } from "../_lib/query-limits";
import { useVisibilityAwareInterval } from "@/app/hooks/useVisibilityAwareInterval";
import QelConnectMark from "@/app/components/ui/brand/QelConnectMark";

import MessageThread from "./messages/MessageThread";
import QueryDatasetPreview from "./panels/QueryDatasetPreview";
import QueryComposer, {
  MAX_QUERY_QUEUE_ITEMS,
  type QueryComposerAttachment,
  type QueryComposerQueueItem,
} from "./composer/QueryComposer";

import {
  DEFAULT_QUERY_TOP_K,
  DashboardOverview,
  IconTooltipButton,
  CollectionScopeItem,
  QueuedQuery,
} from "./query-page/query-page-shared";
import { useQueryPage } from "./query-page/useQueryPage";

export default function QueryPageClient() {
  const {
    activateVersion,
    activeError,
    attachments,
    autoFollowRef,
    availableModels,
    btwInitialQuestion,
    btwOpen,
    btwSelectedText,
    cancelAutoFollow,
    chatEndpointBase,
    clearQueuedQueries,
    collectionOptions,
    collectionScopeLoading,
    confirmDeleteAssistantMessage,
    contextLimit,
    contextUsedTokens,
    deleteAssistantBusy,
    deleteAssistantMessage,
    deleteAssistantMessageId,
    dispatch,
    effectiveModelName,
    embeddingConfigured,
    emptyPrompts,
    filtersOpen,
    handleExistingDocumentSelect,
    handleFilesSelected,
    handleInstallOcr,
    handleModelSelect,
    historyOpen,
    installingOcr,
    isNearBottom,
    loadConversation,
    localOnnxStatus,
    messagesEndRef,
    mounted,
    pendingHistorySyncRef,
    query,
    queryRequestGenerationRef,
    queryRequestInFlight,
    queryRequestInFlightRef,
    queueItems,
    queueItemsRef,
    queuePaused,
    realTimeStats,
    regenerateMessage,
    removeAttachment,
    removeQueuedQuery,
    rerankerConfigured,
    retrievalDepth,
    retryAttachmentStatus,
    retryQueuedQuery,
    saveEditedMessage,
    scopeMenuOpen,
    scrollContainerRef,
    searchMode,
    selectedCitationDocument,
    selectedCollectionId,
    selectedModel,
    selectedProviderOverride,
    setBtwInitialQuestion,
    setBtwOpen,
    setBtwSelectedText,
    setDeleteAssistantMessageId,
    setFiltersOpen,
    setHistoryOpen,
    setQuery,
    setQueuePaused,
    setRetrievalDepth,
    setScopeMenuOpen,
    setSearchMode,
    setSelectedCitationDocument,
    setSelectedCollectionId,
    setSidePanelOpen,
    setSidePanelTraceRequest,
    setThinkingEnabled,
    setWebSearchEnabled,
    sidePanelOpen,
    sidePanelTraceRequest,
    startNewChat,
    state,
    stopStreaming,
    stream,
    submitQuery,
    supportsThinking,
    thinkingEnabled,
    webSearchEnabled,
  } = useQueryPage();

  return (
    <div className="query-theme-scope flex h-full min-h-0 w-full overflow-hidden bg-transparent">
      {(() => {
        const portalTarget =
          typeof document !== "undefined"
            ? document.getElementById("header-layout-controls")
            : null;
        const shouldRenderPortal = mounted && portalTarget;

        if (shouldRenderPortal) {
          return createPortal(
            <div className="border-glass-border bg-surface-0/90 pointer-events-auto flex min-w-max shrink-0 flex-nowrap items-center gap-0.5 rounded-full border p-0.5 shadow-xl backdrop-blur-md sm:gap-1 sm:p-1">
              <IconTooltipButton
                label="Controls"
                active={filtersOpen}
                icon={<Settings2 size={16} />}
                onClick={() => setFiltersOpen(!filtersOpen)}
              />
              <IconTooltipButton
                label="History"
                active={historyOpen}
                icon={<History size={16} />}
                onClick={() => setHistoryOpen(!historyOpen)}
              />
              <IconTooltipButton
                label="BTW side question (Ctrl+Shift+B)"
                active={btwOpen}
                icon={<MessageSquareDashed size={16} />}
                onClick={() => setBtwOpen((prev) => !prev)}
              />
              <IconTooltipButton
                label="Analytics & Trace"
                active={sidePanelOpen}
                icon={<PanelRight size={16} />}
                onClick={() => setSidePanelOpen((prev) => !prev)}
              />
            </div>,
            portalTarget,
          );
        }
        return null;
      })()}
      <div className="relative min-w-0 flex-1 overflow-hidden">
        <div className="flex h-full min-h-0 min-w-0 flex-col">
          <div
            ref={scrollContainerRef}
            onScroll={(event) => {
              autoFollowRef.current = isNearBottom(event.currentTarget);
              if (!autoFollowRef.current) {
                cancelAutoFollow();
              }
            }}
            className="custom-scrollbar scrollbar-hide min-h-0 flex-1 overflow-y-auto pr-12 pl-6"
          >
            {activeError ? (
              <div className="border-danger/20 bg-danger/5 text-danger mx-auto mt-6 flex max-w-5xl items-start gap-3 rounded-2xl border px-4 py-3 text-sm">
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <div>
                  <div className="font-semibold">{activeError.message}</div>
                  <div className="text-muted-foreground mt-1 text-xs">{activeError.code}</div>
                </div>
              </div>
            ) : null}

            <MessageThread
              messages={state.messages}
              emptyPrompts={emptyPrompts}
              activeAssistantId={state.activeAssistantId}
              onRegenerate={regenerateMessage}
              onStartEdit={(messageId) => dispatch({ type: "start_edit", messageId })}
              onCancelEdit={(messageId) => dispatch({ type: "cancel_edit", messageId })}
              onEditDraftChange={(messageId, value) =>
                dispatch({ type: "update_edit_draft", messageId, value })
              }
              onSaveEdit={saveEditedMessage}
              onActivateVersion={activateVersion}
              onDeleteAssistant={deleteAssistantMessage}
              onPreviewDocument={setSelectedCitationDocument}
              onFollowupSelect={(suggestion) => {
                setQuery(suggestion);
                void submitQuery(suggestion, attachments);
              }}
              onQuoteSelect={(quote) => {
                const prefix = `> ${quote}\n\n`;
                setQuery((current) => `${prefix}${current}`.slice(0, 4000));
              }}
              onOpenReasoningTrace={(messageId) => {
                setSidePanelTraceRequest((current) => ({
                  messageId,
                  requestId: (current?.requestId ?? 0) + 1,
                }));
                setSidePanelOpen(true);
              }}
              realTimeStats={realTimeStats}
              localOnnxStatus={localOnnxStatus}
              onInstallOcr={handleInstallOcr}
              installingOcr={installingOcr}
            />
            <div ref={messagesEndRef} />
          </div>

          <div className="shrink-0">
            {localOnnxStatus && (!embeddingConfigured || !rerankerConfigured) ? (
              <div className="mx-auto mb-2 flex w-full max-w-3xl flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-800 dark:text-amber-200">
                <span>
                  {!embeddingConfigured
                    ? "Embedding is not configured. Query can still run with keyword retrieval where available. "
                    : "Embedding is configured. "}
                  {!rerankerConfigured
                    ? "Reranking is optional; Query will retain first-stage results when it is unavailable."
                    : "Reranking is configured."}
                </span>
                <div className="flex items-center gap-2">
                  {!embeddingConfigured ? (
                    <Link
                      href="/dashboard/settings/providers?tab=embedding"
                      className="rounded-lg bg-amber-500/20 px-2.5 py-1 text-[11px] font-bold transition hover:bg-amber-500/30"
                    >
                      Setup Embedding →
                    </Link>
                  ) : null}
                  {!rerankerConfigured ? (
                    <Link
                      href="/dashboard/settings/providers?tab=reranker"
                      className="rounded-lg bg-amber-500/20 px-2.5 py-1 text-[11px] font-bold transition hover:bg-amber-500/30"
                    >
                      Set up optional reranker →
                    </Link>
                  ) : null}
                </div>
              </div>
            ) : null}
            <QueryComposer
              query={query}
              searchMode={searchMode}
              selectedCollectionId={selectedCollectionId}
              collectionOptions={collectionOptions}
              collectionScopeLoading={collectionScopeLoading}
              isStreaming={state.isStreaming}
              requestPending={queryRequestInFlight}
              filtersOpen={filtersOpen}
              supportsThinking={supportsThinking}
              thinkingEnabled={thinkingEnabled}
              webSearchEnabled={webSearchEnabled}
              onQueryChange={setQuery}
              onSearchModeChange={setSearchMode}
              onCollectionChange={setSelectedCollectionId}
              onToggleFilters={() => setFiltersOpen((value) => !value)}
              onThinkingChange={setThinkingEnabled}
              onWebSearchChange={setWebSearchEnabled}
              onStop={stopStreaming}
              modelName={effectiveModelName}
              selectedProviderId={selectedProviderOverride ?? selectedModel?.providerId ?? null}
              availableModels={availableModels}
              onModelSelect={handleModelSelect}
              contextUsedTokens={contextUsedTokens}
              contextLimit={contextLimit}
              attachments={attachments}
              onFilesSelected={handleFilesSelected}
              onExistingDocumentSelect={handleExistingDocumentSelect}
              onRemoveAttachment={removeAttachment}
              onRetryAttachment={retryAttachmentStatus}
              queueItems={queueItems}
              queuePaused={queuePaused}
              onToggleQueuePaused={() => setQueuePaused((paused) => !paused)}
              onRetryQueueItem={retryQueuedQuery}
              onRemoveQueueItem={removeQueuedQuery}
              onClearQueue={clearQueuedQueries}
              onSubmit={(selectedAttachments, queryOverride) =>
                void submitQuery(queryOverride, selectedAttachments)
              }
            />
          </div>
        </div>
      </div>

      <QuerySidePanel
        key={sidePanelTraceRequest?.requestId ?? 0}
        open={sidePanelOpen}
        onClose={() => setSidePanelOpen(false)}
        messages={state.messages}
        traceRequest={sidePanelTraceRequest}
        onPreviewDocument={setSelectedCitationDocument}
      />

      <AnimatePresence>
        {filtersOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="query-config-overlay fixed inset-0 z-40 bg-black/35 backdrop-blur-[1.5px]"
              onClick={() => setFiltersOpen(false)}
            />
            <motion.aside
              initial={{ x: 420, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 420, opacity: 0 }}
              transition={{ type: "spring", damping: 25, stiffness: 200 }}
              className="query-config-drawer fixed top-4 right-4 bottom-4 z-50 flex w-[320px] flex-col overflow-y-auto rounded-[2.5rem] border border-white/10 bg-black/85 p-6 shadow-[0_25px_60px_-15px_rgba(0,0,0,0.7)] backdrop-blur-3xl sm:w-[400px]"
            >
              <div className="mb-6 flex items-center justify-between border-b border-white/10 pb-4">
                <div className="flex items-center gap-2.5">
                  <div className="bg-primary/10 text-primary border-primary/20 flex h-8 w-8 items-center justify-center rounded-xl border shadow-[0_0_15px_rgba(var(--primary),0.15)]">
                    <Settings2 size={16} />
                  </div>
                  <div>
                    <h2 className="text-sm font-bold tracking-widest text-white uppercase">
                      Search Engine
                    </h2>
                    <p className="text-foreground/40 mt-0.5 text-[10px] font-medium tracking-wider uppercase">
                      Configure Workspace RAG
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setFiltersOpen(false)}
                  className="text-foreground/40 rounded-full p-2 transition-all hover:bg-white/10 hover:text-white active:scale-90"
                >
                  <X size={15} />
                </button>
              </div>

              <div className="space-y-6">
                {/* Search Strategy */}
                <div className="space-y-3">
                  <label className="text-foreground/40 block text-[10px] font-bold tracking-[0.2em] uppercase">
                    Search Strategy
                  </label>
                  <div className="grid grid-cols-1 gap-2.5">
                    {[
                      {
                        id: "hybrid" as const,
                        name: "Hybrid Engine",
                        desc: "Runs both retrieval paths, combines their rankings, then reranks when enabled.",
                        technologies: ["Vector", "BM25", "RRF fusion", "Rerank if enabled"],
                        icon: <Sparkles size={14} className="text-primary" />,
                      },
                      {
                        id: "semantic" as const,
                        name: "Semantic Search",
                        desc: "Finds conceptually related passages with embedding-vector similarity.",
                        technologies: ["Embeddings", "Vector similarity", "Rerank if enabled"],
                        icon: <Brain size={14} className="text-purple-400" />,
                      },
                      {
                        id: "keyword" as const,
                        name: "Keyword Match",
                        desc: "Finds exact terms with BM25 lexical ranking.",
                        technologies: ["BM25", "Lexical matching", "Rerank if enabled"],
                        icon: <Hash size={14} className="text-amber-400" />,
                      },
                    ].map((mode) => {
                      const isActive = searchMode === mode.id;
                      return (
                        <button
                          key={mode.id}
                          type="button"
                          aria-pressed={isActive}
                          aria-label={`${mode.name}: ${mode.technologies.join(", ")}`}
                          onClick={() => setSearchMode(mode.id)}
                          className={`group focus-visible:ring-primary/50 relative flex w-full items-start gap-3 overflow-hidden rounded-2xl border p-3.5 text-left transition-all duration-200 focus-visible:ring-2 focus-visible:outline-none ${
                            isActive
                              ? "border-primary/45 from-primary/15 via-primary/[0.08] to-primary/[0.03] text-foreground bg-gradient-to-br shadow-[0_8px_24px_-16px_rgba(var(--primary),0.42)]"
                              : "text-foreground/75 hover:border-primary/25 border-white/10 bg-white/[0.025] hover:bg-white/[0.045]"
                          }`}
                        >
                          <div
                            className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border transition-colors ${
                              isActive
                                ? "border-primary/30 bg-primary/12 text-primary shadow-[inset_0_1px_0_rgba(255,255,255,0.12)]"
                                : "border-white/10 bg-white/[0.045]"
                            }`}
                          >
                            {mode.icon}
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center justify-between">
                              <span className="text-[12px] font-semibold tracking-wide">
                                {mode.name}
                              </span>
                              {isActive && (
                                <span className="bg-primary/15 text-primary border-primary/30 flex h-[18px] w-[18px] items-center justify-center rounded-full border shadow-[0_0_12px_rgba(var(--primary),0.18)]">
                                  <Check size={11} className="stroke-[3]" />
                                </span>
                              )}
                            </div>
                            <p className="text-foreground/55 mt-1 text-[10px] leading-relaxed">
                              {mode.desc}
                            </p>
                            <div className="mt-2.5 flex flex-wrap gap-1.5" aria-hidden="true">
                              {mode.technologies.map((technology, index) => (
                                <span key={technology} className="inline-flex items-center gap-1.5">
                                  {index > 0 ? (
                                    <span
                                      className="text-foreground/35 font-mono text-[9px]"
                                      aria-hidden="true"
                                    >
                                      {mode.id === "hybrid" && index === 1 ? "+" : "→"}
                                    </span>
                                  ) : null}
                                  <span
                                    className={`inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[8px] leading-3 tracking-wide transition-colors ${
                                      isActive
                                        ? "border-primary/25 bg-primary/[0.09] text-primary/90"
                                        : "text-foreground/50 border-white/[0.09] bg-black/[0.08]"
                                    }`}
                                  >
                                    {technology}
                                  </span>
                                </span>
                              ))}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Effort Level */}
                <div className="space-y-3">
                  <label className="text-foreground/40 block text-[10px] font-bold tracking-[0.2em] uppercase">
                    Effort Level
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    {(
                      [
                        [
                          "adaptive",
                          "Adaptive",
                          "Let Query adjust retrieval breadth and effort as evidence develops.",
                        ],
                        [
                          "quick",
                          "Quick",
                          "Prefer the shortest path that fully supports the answer.",
                        ],
                        [
                          "standard",
                          "Standard",
                          "Balanced investigation; deepen when evidence needs it.",
                        ],
                        [
                          "deep",
                          "Deep",
                          "Thorough evidence coverage with parallel research when useful.",
                        ],
                        [
                          "ultra",
                          "Ultra",
                          "Most thorough investigation; use independent researchers when useful.",
                        ],
                      ] as const
                    ).map(([depth, label, description]) => (
                      <button
                        key={depth}
                        type="button"
                        aria-pressed={retrievalDepth === depth}
                        onClick={() => setRetrievalDepth(depth)}
                        className={`rounded-xl border p-3 text-left transition-colors ${retrievalDepth === depth ? "border-primary/40 bg-primary/10" : "border-white/10 bg-white/[0.02] hover:bg-white/[0.05]"}`}
                      >
                        <span className="text-foreground/85 block text-xs font-semibold">
                          {label}
                        </span>
                        <span className="text-foreground/45 mt-1 block text-[10px] leading-relaxed">
                          {description}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Qel Connect Scope */}
                <div className="space-y-3">
                  <label className="text-foreground/40 block text-[10px] font-bold tracking-[0.2em] uppercase">
                    Qel Connect Scope
                  </label>
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => {
                        if (!state.isStreaming && !collectionScopeLoading) {
                          setScopeMenuOpen((current) => !current);
                        }
                      }}
                      disabled={state.isStreaming || collectionScopeLoading}
                      className="text-foreground hover:border-primary/40 hover:bg-primary/[0.04] flex w-full items-center justify-between rounded-2xl border border-white/10 bg-white/[0.02] p-4 text-left text-xs transition-all outline-none disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="text-primary flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-white/10 bg-white/5">
                          <QelConnectMark size={16} />
                        </div>
                        <div className="min-w-0">
                          <p className="text-foreground/90 truncate text-xs font-semibold">
                            {collectionOptions.find((item) => item.id === selectedCollectionId)
                              ?.name ?? "All accessible documents"}
                          </p>
                          <p className="text-foreground/40 mt-0.5 text-[9px] tracking-[0.18em] uppercase">
                            {selectedCollectionId
                              ? "Connected bridge scope"
                              : "Workspace-wide scope"}
                          </p>
                        </div>
                      </div>
                      <ChevronDown
                        size={14}
                        className={`text-foreground/40 ml-3 shrink-0 transition-transform ${scopeMenuOpen ? "rotate-180" : ""}`}
                      />
                    </button>

                    <AnimatePresence>
                      {scopeMenuOpen && (
                        <motion.div
                          initial={{ opacity: 0, y: 8, scale: 0.98 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          exit={{ opacity: 0, y: 6, scale: 0.98 }}
                          transition={{ duration: 0.16, ease: "easeOut" }}
                          className="absolute right-0 left-0 z-30 mt-2 max-h-64 overflow-y-auto rounded-2xl border border-white/10 bg-black/95 p-2 shadow-2xl backdrop-blur-xl"
                        >
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedCollectionId("");
                              setScopeMenuOpen(false);
                            }}
                            className={`flex w-full items-center justify-between rounded-xl px-3 py-3 text-left text-xs transition-all ${
                              !selectedCollectionId
                                ? "bg-primary/15 text-primary font-bold shadow-sm"
                                : "text-foreground/78 hover:bg-white/5"
                            }`}
                          >
                            <div className="flex items-center gap-2.5">
                              <div
                                className={`flex h-6 w-6 items-center justify-center rounded-md border ${
                                  !selectedCollectionId
                                    ? "border-primary/30 bg-primary/10 text-primary"
                                    : "border-white/10 bg-white/5"
                                }`}
                              >
                                <QelConnectMark size={14} />
                              </div>
                              <div>
                                <p className="text-xs font-semibold">All accessible documents</p>
                                <p className="text-foreground/42 mt-0.5 text-[9px] tracking-[0.18em] uppercase">
                                  Full workspace scope
                                </p>
                              </div>
                            </div>
                            {!selectedCollectionId ? (
                              <Check size={13} className="text-primary shrink-0 stroke-[3.5]" />
                            ) : null}
                          </button>

                          {collectionOptions.map((collection) => {
                            const selected = selectedCollectionId === collection.id;
                            return (
                              <button
                                key={collection.id}
                                type="button"
                                onClick={() => {
                                  setSelectedCollectionId(collection.id);
                                  setScopeMenuOpen(false);
                                }}
                                className={`mt-1 flex w-full items-center justify-between rounded-xl px-3 py-3 text-left text-xs transition-all ${
                                  selected
                                    ? "bg-primary/15 text-primary font-bold shadow-sm"
                                    : "text-foreground/78 hover:bg-white/5"
                                }`}
                              >
                                <div className="flex items-center gap-2.5">
                                  <div
                                    className={`flex h-6 w-6 items-center justify-center rounded-md border ${
                                      selected
                                        ? "border-primary/30 bg-primary/10 text-primary"
                                        : "border-white/10 bg-white/5"
                                    }`}
                                  >
                                    <QelConnectMark size={14} />
                                  </div>
                                  <div>
                                    <p className="text-xs font-semibold">{collection.name}</p>
                                    <p className="text-foreground/42 mt-0.5 text-[9px] tracking-[0.18em] uppercase">
                                      Shared Qel Connect bridge
                                    </p>
                                  </div>
                                </div>
                                {selected ? (
                                  <Check
                                    size={13}
                                    className="text-primary ml-3 shrink-0 stroke-[3.5]"
                                  />
                                ) : null}
                              </button>
                            );
                          })}
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </div>
                  <p className="text-foreground/40 mt-2.5 text-[10px] leading-relaxed">
                    Narrow search boundaries to a specific connection bridge when focusing queries
                    on isolated data silos.
                  </p>
                </div>
              </div>
            </motion.aside>
          </>
        )}
        {historyOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="query-history-overlay fixed inset-0 z-40 bg-black/35 backdrop-blur-[1.5px]"
              onClick={() => setHistoryOpen(false)}
            />
            <motion.aside
              initial={{ x: 420, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 420, opacity: 0 }}
              transition={{ type: "spring", damping: 25, stiffness: 200 }}
              style={{
                top: "calc(var(--averqel-desktop-chrome-height, 0px) + 1rem)",
              }}
              className="query-history-drawer fixed right-4 bottom-4 z-50 flex w-[280px] overflow-hidden rounded-[2rem] border border-white/10 bg-black/72 shadow-2xl backdrop-blur-2xl sm:w-[320px]"
            >
              <ChatSidebar
                endpointBase={chatEndpointBase}
                variant="floating"
                currentConversationId={state.currentConversationId}
                onSelectConversation={(id) => {
                  if (queueItemsRef.current.length > 0) {
                    clearQueuedQueries();
                    toast("Queued queries were cleared when you switched conversations.");
                  }
                  setQueuePaused(false);
                  pendingHistorySyncRef.current = false;
                  queryRequestGenerationRef.current += 1;
                  if (queryRequestInFlightRef.current) stream.cancel();
                  clearQueryDraftFiles();
                  void loadConversation(id);
                  setHistoryOpen(false);
                }}
                onNewChat={() => {
                  startNewChat();
                  setHistoryOpen(false);
                }}
                onClose={() => setHistoryOpen(false)}
              />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
      <ConfirmationModal
        isOpen={deleteAssistantMessageId !== null}
        onClose={() => {
          if (deleteAssistantBusy) return;
          setDeleteAssistantMessageId(null);
        }}
        onConfirm={() => void confirmDeleteAssistantMessage()}
        title="Delete AI output?"
        message="This removes the saved answer and all of its generations from the current conversation."
        confirmLabel="Delete Output"
        loading={deleteAssistantBusy}
      />
      {selectedCitationDocument?.sourceType === "dataset" ? (
        <QueryDatasetPreview
          key={`${selectedCitationDocument.id}:${selectedCitationDocument.rowNumbers?.[0] ?? 2}`}
          documentId={selectedCitationDocument.id}
          documentName={selectedCitationDocument.name}
          initialRow={selectedCitationDocument.rowNumbers?.[0]}
          matchedRowCount={selectedCitationDocument.matchedRowCount}
          onClose={() => setSelectedCitationDocument(null)}
        />
      ) : null}
      {selectedCitationDocument && selectedCitationDocument.sourceType !== "dataset" ? (
        <PDFPreviewModal
          key={`${selectedCitationDocument.id}:${selectedCitationDocument.page ?? 1}`}
          isOpen={Boolean(selectedCitationDocument)}
          documentId={selectedCitationDocument.id}
          documentName={selectedCitationDocument.name}
          pageNumber={selectedCitationDocument.page}
          onClose={() => setSelectedCitationDocument(null)}
        />
      ) : null}
      <BtwSidePanel
        isOpen={btwOpen}
        onClose={() => setBtwOpen(false)}
        conversationId={state.currentConversationId}
        endpoint={
          state.currentConversationId
            ? `/chats/${encodeURIComponent(state.currentConversationId)}/btw`
            : null
        }
        surfaceLabel="Query"
        selectedText={btwSelectedText}
        onClearSelectedText={() => setBtwSelectedText(null)}
        initialQuestion={btwInitialQuestion}
        onConsumeInitialQuestion={() => setBtwInitialQuestion(null)}
      />
    </div>
  );
}
