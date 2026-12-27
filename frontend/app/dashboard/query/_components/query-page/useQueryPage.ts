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

import { useQueryStream } from "../../_hooks/useQueryStream";
import { initialQueryThreadState, queryThreadReducer } from "../../_lib/query-thread-reducer";
import { resolveLatestEditableMessageId } from "../../_lib/edit-target";
import { type QueryHistoryMessage } from "../../_lib/stream-protocol";
import QuerySidePanel from "../panels/QuerySidePanel";
import {
  addExistingQueryDocument,
  addQueryFiles,
  clearQueryDraftFiles,
  getQueryUploadsSnapshot,
  QUERY_DRAFT_ID,
  removeQueryFile,
  retryQueryFile,
  subscribeQueryUploads,
} from "../../_lib/query-uploads";
import { MAX_QUERY_ATTACHMENTS } from "../../_lib/query-limits";
import { useVisibilityAwareInterval } from "@/app/hooks/useVisibilityAwareInterval";
import QelConnectMark from "@/app/components/ui/brand/QelConnectMark";

import MessageThread from "../messages/MessageThread";
import QueryDatasetPreview from "../panels/QueryDatasetPreview";
import QueryComposer, {
  MAX_QUERY_QUEUE_ITEMS,
  type QueryComposerAttachment,
  type QueryComposerQueueItem,
} from "../composer/QueryComposer";

import {
  DEFAULT_QUERY_TOP_K,
  DashboardOverview,
  IconTooltipButton,
  CollectionScopeItem,
  QueuedQuery,
} from "./query-page-shared";

export function useQueryPage() {
  const { user } = useAuth();
  const [state, dispatch] = useReducer(queryThreadReducer, initialQueryThreadState);
  const [query, setQuery] = useState("");
  const [localOnnxStatus, setLocalOnnxStatus] = useState<LocalOnnxStatusResponse | null>(null);
  const [installingOcr, setInstallingOcr] = useState(false);
  const embeddingConfigured =
    localOnnxStatus?.embedding_configured ?? localOnnxStatus?.embedding_ready ?? false;
  const rerankerConfigured =
    localOnnxStatus?.reranker_configured ?? localOnnxStatus?.reranker_ready ?? false;

  useEffect(() => {
    let active = true;
    const refreshStatus = () => {
      void fetchWithAuth("/providers/local-onnx/status")
        .then(async (response) => {
          if (!response.ok) return null;
          return (await response.json()) as LocalOnnxStatusResponse;
        })
        .then((status) => {
          if (active && status && typeof status.query_ready === "boolean") {
            setLocalOnnxStatus(status);
          }
        })
        .catch(() => {
          if (active) setLocalOnnxStatus(null);
        });
    };
    refreshStatus();
    window.addEventListener("focus", refreshStatus);
    return () => {
      active = false;
      window.removeEventListener("focus", refreshStatus);
    };
  }, []);

  const handleInstallOcr = useCallback(async () => {
    setInstallingOcr(true);
    const toastId = toast.loading("Installing PP-OCRv5 for local OCR...");
    try {
      const status = await installLocalOnnxModel("ocr");
      setLocalOnnxStatus(status);
      if (!status.ocr.ready) throw new Error("PP-OCRv5 did not report ready after installation");
      toast.success("PP-OCRv5 installed and ready on CPU", { id: toastId });
    } catch (error) {
      toast.error(
        error instanceof Error
          ? error.message
          : "Could not install PP-OCRv5. Check network and retry.",
        { id: toastId },
      );
    } finally {
      setInstallingOcr(false);
    }
  }, []);
  const allUploads = useSyncExternalStore(
    subscribeQueryUploads,
    getQueryUploadsSnapshot,
    getQueryUploadsSnapshot,
  );
  const uploadOwnerId = user ? `${user.tenant_id}:${user.id}` : null;
  useEffect(() => {
    if (!uploadOwnerId) clearQueryDraftFiles();
  }, [uploadOwnerId]);
  const attachments = useMemo(
    () =>
      allUploads.filter(
        (item) => item.draftId === QUERY_DRAFT_ID && item.ownerId === uploadOwnerId,
      ),
    [allUploads, uploadOwnerId],
  );
  const [queueItems, setQueueItems] = useState<QueuedQuery[]>([]);
  const queueItemsRef = useRef<QueuedQuery[]>([]);
  const [queuePaused, setQueuePaused] = useState(false);
  const [queryRequestInFlight, setQueryRequestInFlight] = useState(false);
  const queryRequestInFlightRef = useRef(false);
  const queryRequestGenerationRef = useRef(0);
  const queuedRunActiveRef = useRef(false);
  const queuedRunFailedRef = useRef(false);
  const [searchMode, setSearchMode] = useState<"hybrid" | "semantic" | "keyword">("hybrid");
  const [retrievalDepth, setRetrievalDepth] = useState<
    "adaptive" | "quick" | "standard" | "deep" | "ultra"
  >("adaptive");
  const [supportsThinking, setSupportsThinking] = useState(false);
  const [thinkingEnabled, setThinkingEnabled] = useState(false);
  const [webSearchEnabled, setWebSearchEnabled] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [btwOpen, setBtwOpen] = useState(false);
  const [btwSelectedText, setBtwSelectedText] = useState<string | null>(null);
  const [btwInitialQuestion, setBtwInitialQuestion] = useState<string | null>(null);

  useEffect(() => {
    const onSelectionBtw = (event: Event) => {
      const detail = (event as CustomEvent<{ text?: string }>).detail;
      if (detail?.text) {
        setBtwSelectedText(detail.text);
      }
      setBtwOpen(true);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === "b") {
        event.preventDefault();
        setBtwOpen((prev) => !prev);
      }
    };
    window.addEventListener("query:btw-selection", onSelectionBtw);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("query:btw-selection", onSelectionBtw);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);
  const [scopeMenuOpen, setScopeMenuOpen] = useState(false);
  const [collectionOptions, setCollectionOptions] = useState<CollectionScopeItem[]>([]);
  const [selectedCollectionId, setSelectedCollectionId] = useState("");
  const [selectedCollectionDocumentIds, setSelectedCollectionDocumentIds] = useState<
    string[] | null
  >(null);
  const [collectionScopeLoading, setCollectionScopeLoading] = useState(false);
  const [selectedCitationDocument, setSelectedCitationDocument] = useState<{
    id: string;
    name: string;
    page?: number;
    sourceType?: string;
    rowNumbers?: number[];
    matchedRowCount?: number;
  } | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [sidePanelOpen, setSidePanelOpen] = useState(false);
  const [sidePanelTraceRequest, setSidePanelTraceRequest] = useState<{
    messageId: string;
    requestId: number;
  } | null>(null);
  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    queueMicrotask(() => setMounted(true));
  }, []);
  const [deleteAssistantMessageId, setDeleteAssistantMessageId] = useState<string | null>(null);
  const [deleteAssistantBusy, setDeleteAssistantBusy] = useState(false);

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const autoFollowRef = useRef(true);
  const scrollRafRef = useRef<number | null>(null);
  const pendingHistorySyncRef = useRef(false);
  const modelSwitchRef = useRef<Promise<void> | null>(null);
  const modelSelectionVersionRef = useRef(0);
  const searchParams = useSearchParams();
  const docId = searchParams.get("docId");
  const selectedCollectionName = useMemo(
    () => collectionOptions.find((item) => item.id === selectedCollectionId)?.name ?? null,
    [collectionOptions, selectedCollectionId],
  );
  const chatEndpointBase = "/chats";
  const streamEndpoint = "/queries/stream";
  const conversationKind = "query";

  const stream = useQueryStream(
    useMemo(
      () => ({
        onEvent: (event) => {
          if (queuedRunActiveRef.current && event.event === "error") {
            queuedRunFailedRef.current = true;
          }
          dispatch({ type: "stream_event", event });
        },
        onTransportError: (error) => {
          if (queuedRunActiveRef.current) queuedRunFailedRef.current = true;
          dispatch({ type: "stream_failed", error });
        },
        onUserCancel: () => dispatch({ type: "stream_interrupted" }),
        onFinally: () => dispatch({ type: "stream_finished" }),
      }),
      [dispatch],
    ),
  );

  const scrollAnchor = useMemo(() => {
    const lastMessage = state.messages[state.messages.length - 1];
    if (!lastMessage) {
      return "empty";
    }
    const activeVersion = lastMessage.versions.find(
      (version) => version.id === lastMessage.activeVersionId,
    );
    return [
      lastMessage.id,
      lastMessage.content.length,
      lastMessage.blocks.length,
      lastMessage.status,
      activeVersion?.rawContent?.length ?? lastMessage.rawContent?.length ?? 0,
      state.isStreaming ? "streaming" : "idle",
    ].join(":");
  }, [state.isStreaming, state.messages]);

  const [availableModels, setAvailableModels] = useState<
    Array<{
      providerId: string;
      providerName: string;
      providerType: string;
      modelName: string;
      displayName: string;
      quantization?: string | null;
      contextWindow?: number | null;
      contextWindowSource?: string | null;
    }>
  >([]);
  const [selectedProviderOverride, setSelectedProviderOverride] = useState<string | null>(null);
  const [selectedModelOverride, setSelectedModelOverride] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const fetchModels = async () => {
      try {
        const [providersList, assignmentsList] = await Promise.all([
          listProviders(),
          listAssignments().catch(() => []),
        ]);
        if (!active) return;

        const chatAssignment = assignmentsList.find(
          (assignment) => assignment.feature_scope === "chat" && assignment.enabled,
        );
        if (chatAssignment?.model_name) {
          setSelectedModelOverride(chatAssignment.model_name);
          setSelectedProviderOverride(chatAssignment.provider_config_id);
        }

        const chatProviders = providersList.filter((p) => p.enabled && p.supports_chat);
        const fallbackModels = chatProviders.flatMap((provider) => {
          const modelName = provider.default_chat_model?.trim();
          return modelName
            ? [
                {
                  providerId: provider.id,
                  providerName: provider.display_name,
                  providerType: provider.provider_type,
                  modelName,
                  displayName: modelName,
                  contextWindow: null,
                  contextWindowSource: "provider_default",
                },
              ]
            : [];
        });
        if (chatAssignment?.model_name && chatAssignment.provider_config_id) {
          fallbackModels.push({
            providerId: chatAssignment.provider_config_id,
            providerName:
              chatProviders.find((provider) => provider.id === chatAssignment.provider_config_id)
                ?.display_name ?? "Assigned provider",
            providerType:
              chatProviders.find((provider) => provider.id === chatAssignment.provider_config_id)
                ?.provider_type ?? "",
            modelName: chatAssignment.model_name,
            displayName: chatAssignment.model_name,
            contextWindow: null,
            contextWindowSource: "assignment",
          });
        }
        if (active) setAvailableModels(fallbackModels);

        const allChatModels: Array<{
          providerId: string;
          providerName: string;
          providerType: string;
          modelName: string;
          displayName: string;
          contextWindow?: number | null;
          contextWindowSource?: string | null;
        }> = [];

        await Promise.all(
          chatProviders.map(async (provider) => {
            try {
              const models = await listProviderModels(provider.id, {
                timeoutMs: 8_000,
                silentTimeout: true,
              });
              const chatOnly = models.filter((m) => m.model_kind === "chat");
              if (active) {
                allChatModels.push(
                  ...chatOnly.map((m) => ({
                    providerId: provider.id,
                    providerName: provider.display_name,
                    providerType: provider.provider_type,
                    modelName: m.model_name,
                    displayName: m.display_name || m.model_name,
                    quantization:
                      typeof m.capabilities_json.quantization === "string"
                        ? m.capabilities_json.quantization
                        : null,
                    contextWindow: m.context_window,
                    contextWindowSource:
                      typeof m.capabilities_json.context_window_source === "string"
                        ? m.capabilities_json.context_window_source
                        : null,
                  })),
                );
              }
            } catch (err) {
              console.error(`Failed to list models for provider ${provider.id}`, err);
            }
          }),
        );

        if (active) {
          const merged = new Map(
            [...allChatModels, ...fallbackModels].map((model) => [
              `${model.providerId}:${model.modelName}`,
              model,
            ]),
          );
          setAvailableModels([...merged.values()]);
        }
      } catch (err) {
        console.error("Failed to load models", err);
      }
    };

    void fetchModels();
    return () => {
      active = false;
    };
  }, []);

  const handleModelSelect = useCallback(
    (providerId: string, modelName: string) => {
      const previousModel = selectedModelOverride;
      const previousProvider = selectedProviderOverride;
      const selectionVersion = ++modelSelectionVersionRef.current;

      // Optimistic UI keeps both composers truthful immediately after the click.
      setSelectedModelOverride(modelName);
      setSelectedProviderOverride(providerId);

      const waitForPrevious = modelSwitchRef.current ?? Promise.resolve();
      const operation = waitForPrevious
        .catch(() => undefined)
        .then(async () => {
          const toastId = toast.loading("Switching model...");
          try {
            const assignmentsList = await listAssignments();
            const chatAssignment = assignmentsList.find((a) => a.feature_scope === "chat");

            if (chatAssignment) {
              await updateAssignment(chatAssignment.id, {
                provider_config_id: providerId,
                model_name: modelName,
                enabled: true,
              });
            } else {
              await createAssignment({
                feature_scope: "chat",
                provider_config_id: providerId,
                model_name: modelName,
                enabled: true,
              });
            }

            toast.success(`Switched model to ${modelName}`, { id: toastId });
          } catch (err) {
            console.error("Failed to switch model", err);
            if (selectionVersion === modelSelectionVersionRef.current) {
              setSelectedModelOverride(previousModel);
              setSelectedProviderOverride(previousProvider);
            }
            toast.error("Failed to switch model", { id: toastId });
          }
        });

      modelSwitchRef.current = operation;
      void operation.finally(() => {
        if (modelSwitchRef.current === operation) modelSwitchRef.current = null;
      });
      return operation;
    },
    [selectedModelOverride, selectedProviderOverride],
  );

  const isNearBottom = useCallback((element: HTMLDivElement) => {
    const remaining = element.scrollHeight - element.scrollTop - element.clientHeight;
    return remaining <= 120;
  }, []);

  const cancelAutoFollow = useCallback(() => {
    if (scrollRafRef.current !== null) {
      window.cancelAnimationFrame(scrollRafRef.current);
      scrollRafRef.current = null;
    }
  }, []);

  const stepAutoFollow = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container || !autoFollowRef.current) {
      cancelAutoFollow();
      return;
    }

    const target = Math.max(0, container.scrollHeight - container.clientHeight);
    // Streaming content changes the document height every few milliseconds.
    // Snap once per content update instead of easing forever; the latter causes
    // a visible oscillation when Markdown blocks change height.
    if (Math.abs(container.scrollTop - target) > 1) {
      container.scrollTop = target;
    }
    scrollRafRef.current = null;
  }, [cancelAutoFollow]);

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container || !autoFollowRef.current) {
      return;
    }

    if (scrollRafRef.current === null) {
      scrollRafRef.current = window.requestAnimationFrame(stepAutoFollow);
    }

    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (!autoFollowRef.current || scrollRafRef.current !== null) return;
      scrollRafRef.current = window.requestAnimationFrame(stepAutoFollow);
    });
    observer.observe(container);
    if (container.firstElementChild) observer.observe(container.firstElementChild);
    return () => observer.disconnect();
  }, [scrollAnchor, state.activeAssistantId, state.isStreaming, stepAutoFollow]);

  const loadConversation = useCallback(
    async (conversationId: string) => {
      const response = (await fetchWithAuth(
        `${chatEndpointBase}/${conversationId}/messages`,
      )) as Response;
      if (!response.ok) {
        if (response.status === 404) {
          dispatch({ type: "reset_thread" });
        }
        return;
      }
      const payload = (await response.json()) as { messages: QueryHistoryMessage[] };
      dispatch({ type: "load_history", conversationId, messages: payload.messages });
    },
    [chatEndpointBase],
  );

  useEffect(() => {
    if (!state.isStreaming && pendingHistorySyncRef.current && state.currentConversationId) {
      if (
        !queuePaused &&
        (queueItems.length > 0 || queryRequestInFlight || queryRequestInFlightRef.current)
      ) {
        return;
      }
      pendingHistorySyncRef.current = false;
      if (state.streamError) {
        return;
      }
      void loadConversation(state.currentConversationId);
    }
  }, [
    loadConversation,
    queueItems.length,
    queuePaused,
    queryRequestInFlight,
    state.currentConversationId,
    state.isStreaming,
    state.streamError,
  ]);

  useEffect(() => {
    let active = true;
    const loadCapabilities = async () => {
      const response = (await fetchWithAuth("/queries/capabilities/chat", {
        timeoutMs: 8_000,
        silentTimeout: true,
      })) as Response;
      if (!response.ok || !active) {
        return;
      }
      const payload = (await response.json()) as {
        context_limit?: number | null;
        context_limit_source?: string | null;
        model_name?: string | null;
        provider_type?: string | null;
        supports_thinking?: boolean;
        supports_thinking_toggle?: boolean;
      };
      const supported = Boolean(payload.supports_thinking_toggle ?? payload.supports_thinking);
      setSupportsThinking(supported);
      setThinkingEnabled(supported);
      if (
        typeof payload.context_limit === "number" &&
        payload.context_limit > 0 &&
        typeof payload.model_name === "string" &&
        payload.model_name.trim()
      ) {
      }
      if (!supported) {
        setThinkingEnabled(false);
      }
    };
    void loadCapabilities().catch((error: unknown) => {
      if (active) {
        setSupportsThinking(false);
        setThinkingEnabled(false);
        console.warn("Query model capabilities could not be loaded; using safe defaults.", error);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const loadCollections = async () => {
      try {
        const response = (await fetchWithAuth("/collections")) as Response;
        if (!response.ok || !active) {
          const fallback = (await fetchWithAuth(
            "/documents/organization/smart-collections",
          )) as Response;
          if (fallback.ok && active) {
            const data = (await fallback.json()) as { items?: Array<{ id: string; name: string }> };
            if (Array.isArray(data?.items)) {
              setCollectionOptions(data.items.map((item) => ({ id: item.id, name: item.name })));
            }
          }
          return;
        }
        const data = await response.json();
        const payload = Array.isArray(data) ? data : data?.items || [];
        if (!active) {
          return;
        }
        setCollectionOptions(
          payload.map((item: { id: string; name: string }) => ({ id: item.id, name: item.name })),
        );
      } catch (error) {
        console.error("Failed to load collection query scope", error);
      }
    };
    void loadCollections();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    if (!selectedCollectionId) {
      queueMicrotask(() => {
        setSelectedCollectionDocumentIds(null);
        setCollectionScopeLoading(false);
      });
      return;
    }
    // Collection scope is resolved server-side. This avoids loading every
    // document ID into the browser and removes the old 50-ID query ceiling.
    queueMicrotask(() => {
      if (active) {
        setSelectedCollectionDocumentIds(null);
        setCollectionScopeLoading(false);
      }
    });
    return () => {
      active = false;
    };
  }, [selectedCollectionId]);

  const [dashboardOverview, setDashboardOverview] = useState<DashboardOverview | null>(null);
  const [statsPollDelay, setStatsPollDelay] = useState(20_000);
  const statsRequestInFlight = useRef(false);
  const statsFailureCount = useRef(0);

  const loadQueryStats = useCallback(async () => {
    if (statsRequestInFlight.current || queryRequestInFlightRef.current) return;
    statsRequestInFlight.current = true;
    try {
      const response = (await fetchWithAuth("/dashboard/query-stats", {
        timeoutMs: 8_000,
        silentTimeout: true,
      })) as Response;
      if (!response.ok) {
        throw new Error(`Dashboard query stats request failed (${response.status})`);
      }
      const data = (await response.json()) as DashboardOverview;
      setDashboardOverview(data);
      statsFailureCount.current = 0;
      setStatsPollDelay(20_000);
    } catch (error) {
      if (statsFailureCount.current === 0) {
        console.warn("Failed to load dashboard query stats; retrying with backoff.", error);
      }
      statsFailureCount.current += 1;
      setStatsPollDelay(Math.min(20_000 * 2 ** statsFailureCount.current, 120_000));
    } finally {
      statsRequestInFlight.current = false;
    }
  }, []);

  useEffect(() => {
    queueMicrotask(() => void loadQueryStats());
  }, [loadQueryStats]);

  useVisibilityAwareInterval(() => void loadQueryStats(), statsPollDelay);

  const realTimeStats = useMemo(() => {
    if (!dashboardOverview) return null;
    const stats = dashboardOverview.stats || {};
    const breakdown = dashboardOverview.document_breakdown || {};
    const runtimes = dashboardOverview.provider_runtimes || [];

    const totalDocs =
      (breakdown.indexed || 0) +
      (breakdown.failed || 0) +
      (breakdown.processing || 0) +
      (breakdown.queued || 0);
    const indexHealth = totalDocs > 0 ? ((breakdown.indexed || 0) / totalDocs) * 100 : 100;

    const embeddingRuntime = runtimes.find((r) => r.feature_scope === "embeddings");
    const chatRuntime = runtimes.find((r) => r.feature_scope === "chat");
    const measuredLatencyValue = embeddingRuntime?.latency_ms ?? chatRuntime?.latency_ms;
    const measuredLatency = typeof measuredLatencyValue === "number" ? measuredLatencyValue : null;

    return {
      totalDocuments: stats.total_documents || 0,
      totalQueries: stats.total_queries || 0,
      activeJobs: stats.active_jobs || 0,
      storageBytes: stats.storage_used_bytes || 0,
      indexHealth,
      latencyMs: measuredLatency,
    };
  }, [dashboardOverview]);

  const scopedDocumentIds = useMemo(() => {
    if (docId) {
      if (selectedCollectionDocumentIds) {
        return selectedCollectionDocumentIds.includes(docId) ? [docId] : [];
      }
      return [docId];
    }
    return selectedCollectionDocumentIds;
  }, [docId, selectedCollectionDocumentIds]);

  const collectionQueryFilters = useMemo(() => {
    const filters: { document_ids?: string[]; collection_id?: string } = {};
    if (scopedDocumentIds) filters.document_ids = scopedDocumentIds;
    if (selectedCollectionId) filters.collection_id = selectedCollectionId;
    return filters;
  }, [scopedDocumentIds, selectedCollectionId]);

  const updateQueue = useCallback((update: (current: QueuedQuery[]) => QueuedQuery[]) => {
    const next = update(queueItemsRef.current);
    queueItemsRef.current = next;
    setQueueItems(next);
  }, []);

  const handleFilesSelected = useCallback(
    (fileList: FileList | null) => {
      if (!fileList?.length) return;
      const selectedFiles = Array.from(fileList);
      if (!uploadOwnerId) {
        toast.error("Sign in again before uploading query attachments.");
        return;
      }
      const addedCount = addQueryFiles(selectedFiles, uploadOwnerId);
      if (addedCount < selectedFiles.length) {
        toast.error(`A query can include up to ${MAX_QUERY_ATTACHMENTS} documents.`);
      }
    },
    [uploadOwnerId],
  );

  const handleExistingDocumentSelect = useCallback(
    (document: { document_id: string; filename: string; size_bytes: number; tabular: boolean }) => {
      if (!uploadOwnerId) {
        toast.error("Sign in again before attaching Documents Hub files.");
        return;
      }
      if (!addExistingQueryDocument(document, uploadOwnerId)) {
        toast.error("This file is already attached or the 10 file limit has been reached.");
      }
    },
    [uploadOwnerId],
  );

  const retryAttachmentStatus = useCallback((attachmentId: string) => {
    retryQueryFile(attachmentId);
  }, []);

  const removeAttachment = useCallback((attachmentId: string) => {
    removeQueryFile(attachmentId);
  }, []);

  const emptyPrompts = useMemo(() => {
    if (selectedCollectionName) {
      return [
        `What are the most important findings in ${selectedCollectionName}?`,
        `Compare the documents in ${selectedCollectionName} and show the differences that matter.`,
        `Which files in ${selectedCollectionName} support the strongest answer for this topic?`,
        `Answer only from ${selectedCollectionName} and cite the supporting evidence.`,
      ];
    }

    if (docId) {
      return [
        "Summarize the selected document with grounded citations.",
        "What are the key claims, risks, and action points in this document?",
        "Show the strongest evidence from this document only.",
        "Turn this document into a short evidence-based brief.",
      ];
    }

    return [
      "What are the most important findings across my indexed documents?",
      "Compare related documents and highlight the differences that actually matter.",
      "Which files contain the strongest evidence for this topic?",
      "Answer only from grounded evidence and show the supporting citations.",
    ];
  }, [docId, selectedCollectionName]);

  const runQueuedQuery = useCallback(
    async (item: QueuedQuery) => {
      if (queryRequestInFlightRef.current) return;
      const requestGeneration = queryRequestGenerationRef.current;
      queryRequestInFlightRef.current = true;
      queuedRunActiveRef.current = true;
      queuedRunFailedRef.current = false;
      setQueryRequestInFlight(true);
      try {
        // A provider assignment is persisted asynchronously. Preserve model-switch
        // ordering before sending either a typed or queued query.
        await modelSwitchRef.current;
        if (requestGeneration !== queryRequestGenerationRef.current) return;
        autoFollowRef.current = true;
        dispatch({ type: "submit_query", query: item.query });
        pendingHistorySyncRef.current = true;
        await stream.start({
          endpoint: streamEndpoint,
          body: {
            query: item.query,
            top_k: DEFAULT_QUERY_TOP_K,
            conversation_id: state.currentConversationId,
            conversation_kind: conversationKind,
            search_mode: item.searchMode,
            retrieval_depth: item.retrievalDepth,
            thinking_enabled: supportsThinking && item.thinkingEnabled,
            web_search_enabled: Boolean(item.webSearchEnabled),
            filters: {
              ...item.filters,
              ...(item.documentIds.length ? { attached_document_ids: item.documentIds } : {}),
            },
          },
        });
        if (queuedRunFailedRef.current && requestGeneration === queryRequestGenerationRef.current) {
          updateQueue((current) => [
            { ...item, status: "failed" },
            ...current.filter((queued) => queued.id !== item.id),
          ]);
          setQueuePaused(true);
        }
      } finally {
        queuedRunActiveRef.current = false;
        queryRequestInFlightRef.current = false;
        setQueryRequestInFlight(false);
      }
    },
    [
      conversationKind,
      state.currentConversationId,
      stream,
      streamEndpoint,
      supportsThinking,
      updateQueue,
    ],
  );

  const submitQuery = useCallback(
    (nextQuery?: string, selectedAttachments: QueryComposerAttachment[] = []) => {
      const effectiveQuery = (nextQuery ?? query).trim();
      if (!effectiveQuery) return;
      if (/^\/btw(?:\s|$)/i.test(effectiveQuery)) {
        const q = effectiveQuery.slice(4).trim();
        setBtwInitialQuestion(q || null);
        setBtwOpen(true);
        setQuery("");
        return;
      }

      const readyAttachments = selectedAttachments.filter(
        (attachment) => attachment.status === "ready" && attachment.documentId,
      );
      if (readyAttachments.length !== selectedAttachments.length) {
        toast.error("Wait until each attached document is indexed before sending.");
        return;
      }

      const item: QueuedQuery = {
        id: crypto.randomUUID(),
        query: effectiveQuery,
        attachments: readyAttachments.map((attachment) => ({
          id: attachment.id,
          name: attachment.name,
        })),
        documentIds: readyAttachments.map((attachment) => attachment.documentId!),
        filters: { ...collectionQueryFilters },
        searchMode,
        retrievalDepth,
        thinkingEnabled: supportsThinking && thinkingEnabled,
        webSearchEnabled,
      };

      const shouldQueue =
        state.isStreaming ||
        queryRequestInFlightRef.current ||
        queueItemsRef.current.length > 0 ||
        queuePaused;
      if (shouldQueue && queueItemsRef.current.length >= MAX_QUERY_QUEUE_ITEMS) {
        toast.error("The query queue is full. Remove or send an item before adding another.");
        return;
      }

      setQuery("");
      clearQueryDraftFiles();

      if (shouldQueue) {
        updateQueue((current) => [...current, item]);
        return;
      }
      void runQueuedQuery(item);
    },
    [
      collectionQueryFilters,
      query,
      queuePaused,
      runQueuedQuery,
      searchMode,
      retrievalDepth,
      state.isStreaming,
      supportsThinking,
      thinkingEnabled,
      webSearchEnabled,
      updateQueue,
    ],
  );

  useEffect(() => {
    if (
      state.isStreaming ||
      queryRequestInFlight ||
      queryRequestInFlightRef.current ||
      queuePaused ||
      queueItems.length === 0
    ) {
      return;
    }
    const next = queueItemsRef.current[0];
    if (!next) return;
    if (next.status === "failed") {
      setQueuePaused(true);
      return;
    }
    updateQueue((current) => current.filter((item) => item.id !== next.id));
    void runQueuedQuery(next);
  }, [
    queueItems,
    queuePaused,
    queryRequestInFlight,
    runQueuedQuery,
    state.isStreaming,
    updateQueue,
  ]);

  const removeQueuedQuery = useCallback(
    (id: string) => {
      updateQueue((current) => current.filter((item) => item.id !== id));
      if (queueItemsRef.current.length <= 1) setQueuePaused(false);
    },
    [updateQueue],
  );
  const retryQueuedQuery = useCallback(
    (id: string) => {
      updateQueue((current) =>
        current.map((item) => (item.id === id ? { ...item, status: "queued" } : item)),
      );
      setQueuePaused(false);
    },
    [updateQueue],
  );
  const clearQueuedQueries = useCallback(() => {
    updateQueue(() => []);
    setQueuePaused(false);
  }, [updateQueue]);

  const startNewChat = useCallback(() => {
    queryRequestGenerationRef.current += 1;
    stream.cancel();
    pendingHistorySyncRef.current = false;
    setQuery("");
    clearQueuedQueries();
    setQueuePaused(false);
    clearQueryDraftFiles();
    autoFollowRef.current = true;
    dispatch({ type: "reset_thread" });
  }, [clearQueuedQueries, stream]);

  const stopStreaming = useCallback(() => {
    queryRequestGenerationRef.current += 1;
    if (queueItemsRef.current.length > 0) setQueuePaused(true);
    stream.cancel();
  }, [stream]);

  const regenerateMessage = useCallback(
    async (assistantMessageId: string) => {
      if (
        !state.currentConversationId ||
        state.isStreaming ||
        queryRequestInFlightRef.current ||
        queueItemsRef.current.length > 0
      ) {
        return;
      }
      autoFollowRef.current = true;
      dispatch({ type: "start_regenerate", assistantMessageId });
      pendingHistorySyncRef.current = true;
      await stream.start({
        endpoint: `${chatEndpointBase}/${state.currentConversationId}/messages/${assistantMessageId}/regenerate/stream`,
        body: {
          top_k: DEFAULT_QUERY_TOP_K,
          search_mode: searchMode,
          retrieval_depth: retrievalDepth,
          document_id: scopedDocumentIds?.length === 1 ? scopedDocumentIds[0] : docId,
          filters: collectionQueryFilters,
          thinking_enabled: supportsThinking && thinkingEnabled,
          web_search_enabled: webSearchEnabled,
        },
      });
    },
    [
      chatEndpointBase,
      docId,
      searchMode,
      retrievalDepth,
      scopedDocumentIds,
      collectionQueryFilters,
      state.currentConversationId,
      state.isStreaming,
      stream,
      supportsThinking,
      thinkingEnabled,
      webSearchEnabled,
    ],
  );

  const saveEditedMessage = useCallback(
    async (messageId: string, content: string) => {
      if (
        !state.currentConversationId ||
        state.isStreaming ||
        queryRequestInFlightRef.current ||
        queueItemsRef.current.length > 0
      ) {
        return;
      }
      const trimmed = content.trim();
      if (!trimmed) {
        return;
      }
      autoFollowRef.current = true;
      const userIndex = state.messages.findIndex((message) => message.id === messageId);
      const assistantMessageId =
        userIndex >= 0
          ? state.messages[userIndex + 1]?.role === "assistant"
            ? state.messages[userIndex + 1]?.id
            : null
          : null;
      dispatch({ type: "commit_user_edit", messageId, content: trimmed });
      if (assistantMessageId) {
        dispatch({ type: "start_regenerate", assistantMessageId });
      }
      pendingHistorySyncRef.current = true;

      const editableMessageId = await resolveLatestEditableMessageId({
        fetcher: fetchWithAuth,
        endpointBase: chatEndpointBase,
        conversationId: state.currentConversationId,
        fallbackMessageId: messageId,
      });

      await stream.start({
        endpoint: `${chatEndpointBase}/${state.currentConversationId}/messages/${editableMessageId}/edit-and-regenerate/stream`,
        body: {
          content: trimmed,
          top_k: DEFAULT_QUERY_TOP_K,
          search_mode: searchMode,
          retrieval_depth: retrievalDepth,
          document_id: scopedDocumentIds?.length === 1 ? scopedDocumentIds[0] : docId,
          filters: collectionQueryFilters,
          thinking_enabled: supportsThinking && thinkingEnabled,
          web_search_enabled: webSearchEnabled,
        },
      });
    },
    [
      chatEndpointBase,
      docId,
      searchMode,
      retrievalDepth,
      scopedDocumentIds,
      collectionQueryFilters,
      state.currentConversationId,
      state.isStreaming,
      state.messages,
      stream,
      supportsThinking,
      thinkingEnabled,
      webSearchEnabled,
    ],
  );

  const activateVersion = useCallback(
    async (messageId: string, versionId: string) => {
      if (!state.currentConversationId) {
        return;
      }
      dispatch({ type: "activate_version", messageId, versionId });
      const response = (await fetchWithAuth(
        `${chatEndpointBase}/${state.currentConversationId}/messages/${messageId}/versions/${versionId}/activate`,
        { method: "PATCH" },
      )) as Response;
      if (!response.ok) {
        void loadConversation(state.currentConversationId);
      }
    },
    [chatEndpointBase, loadConversation, state.currentConversationId],
  );

  const deleteAssistantMessage = useCallback(
    async (messageId: string) => {
      if (!state.currentConversationId || state.isStreaming) {
        return;
      }
      setDeleteAssistantMessageId(messageId);
    },
    [state.currentConversationId, state.isStreaming],
  );

  const confirmDeleteAssistantMessage = useCallback(async () => {
    if (!state.currentConversationId || !deleteAssistantMessageId || deleteAssistantBusy) {
      return;
    }

    setDeleteAssistantBusy(true);
    try {
      const response = (await fetchWithAuth(
        `${chatEndpointBase}/${state.currentConversationId}/messages/${deleteAssistantMessageId}`,
        { method: "DELETE" },
      )) as Response;
      if (!response.ok) {
        return;
      }
      dispatch({ type: "delete_message_local", messageId: deleteAssistantMessageId });
      setDeleteAssistantMessageId(null);
    } catch (error) {
      console.error("Delete assistant message failed", error);
    } finally {
      setDeleteAssistantBusy(false);
    }
  }, [
    chatEndpointBase,
    deleteAssistantBusy,
    deleteAssistantMessageId,
    state.currentConversationId,
    dispatch,
  ]);
  const effectiveModelName = selectedModelOverride ?? state.lastModelName ?? null;
  const selectedModel =
    availableModels.find(
      (model) =>
        model.modelName === effectiveModelName &&
        (!selectedProviderOverride || model.providerId === selectedProviderOverride),
    ) ?? availableModels.find((model) => model.modelName === effectiveModelName);
  const latestAssistant = [...state.messages]
    .reverse()
    .find((message) => message.role === "assistant");
  const contextUsedTokens =
    latestAssistant?.metrics?.contextUsedTokens ?? latestAssistant?.metrics?.totalTokens ?? null;
  const contextLimit =
    selectedModel?.contextWindow ?? latestAssistant?.metrics?.contextLimit ?? null;
  const activeError = state.streamError;
  return {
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
  };
}
