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
import BtwSidePanel from "@/app/components/ui/BtwSidePanel";
import PDFPreviewModal from "@/app/dashboard/query/_components/PDFPreviewModal";
import ConfirmationModal from "@/app/components/ui/ConfirmationModal";
import { useAuth } from "@/app/context/AuthContext";
import { fetchWithAuth } from "@/lib/api";
import type { LocalOnnxStatusResponse } from "@/lib/providers-api";
import {
  installLocalOnnxModel,
  listProviders,
  listProviderModels,
  listAssignments,
  createAssignment,
  updateAssignment,
} from "@/lib/providers-api";

import { useQueryStream } from "../_hooks/useQueryStream";
import { initialQueryThreadState, queryThreadReducer } from "../_lib/query-thread-reducer";
import { resolveLatestEditableMessageId } from "../_lib/edit-target";
import { type QueryHistoryMessage } from "../_lib/stream-protocol";
import QuerySidePanel from "./QuerySidePanel";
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
import QelConnectMark from "@/app/components/ui/QelConnectMark";

import MessageThread from "./MessageThread";
import QueryDatasetPreview from "./QueryDatasetPreview";
import QueryComposer, {
  MAX_QUERY_QUEUE_ITEMS,
  type QueryComposerAttachment,
  type QueryComposerQueueItem,
} from "./QueryComposer";

const DEFAULT_QUERY_TOP_K = 5;

interface DashboardOverview {
  stats?: Record<string, number>;
  document_breakdown?: Record<string, number>;
  provider_runtimes?: Array<Record<string, unknown>>;
}

function IconTooltipButton({
  label,
  active,
  icon,
  onClick,
}: {
  label: string;
  active: boolean;
  icon: ReactNode;
  onClick: () => void;
}) {
  const [open, setOpen] = useState(false);
  const pressTimerRef = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (pressTimerRef.current) window.clearTimeout(pressTimerRef.current);
    },
    [],
  );

  const hide = () => {
    setOpen(false);
    if (pressTimerRef.current) {
      window.clearTimeout(pressTimerRef.current);
      pressTimerRef.current = null;
    }
  };

  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      onPointerEnter={(event) => {
        if (event.pointerType === "mouse") setOpen(true);
      }}
      onPointerLeave={hide}
      onFocus={() => setOpen(true)}
      onBlur={hide}
      onPointerDown={(event) => {
        if (event.pointerType === "touch" || event.pointerType === "pen") {
          pressTimerRef.current = window.setTimeout(() => setOpen(true), 450);
        }
      }}
      onPointerUp={hide}
      onPointerCancel={hide}
      className={`group relative inline-flex h-8 w-8 items-center justify-center rounded-full transition-all sm:h-10 sm:w-10 ${
        active
          ? "bg-primary text-primary-foreground shadow-[0_0_15px_rgba(var(--primary),0.3)]"
          : "text-foreground/70 hover:bg-surface-2 hover:text-primary"
      }`}
    >
      {icon}
      <span
        role="tooltip"
        aria-hidden={!open}
        className={`workspace-icon-tooltip pointer-events-none absolute top-full left-1/2 z-40 mt-2 -translate-x-1/2 rounded-full border border-white/10 bg-black/85 px-3 py-1 text-[10px] font-semibold tracking-[0.22em] whitespace-nowrap text-white uppercase shadow-[0_12px_30px_rgba(0,0,0,0.35)] transition ${
          open ? "translate-y-0 opacity-100" : "translate-y-1 opacity-0"
        }`}
      >
        {label}
      </span>
    </button>
  );
}

interface CollectionScopeItem {
  id: string;
  name: string;
}

interface QueuedQuery extends QueryComposerQueueItem {
  documentIds: string[];
  filters: { document_ids?: string[]; collection_id?: string };
  searchMode: "hybrid" | "semantic" | "keyword";
  retrievalDepth: "adaptive" | "quick" | "standard" | "deep" | "ultra";
  thinkingEnabled: boolean;
  webSearchEnabled?: boolean;
}

export default function QueryPageClient() {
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
