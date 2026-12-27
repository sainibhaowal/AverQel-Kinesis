"use client";
import { useComposerVoiceDictation } from "./useComposerVoiceDictation";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

/* Local object URLs are short-lived, private composer previews; Next image optimization cannot fetch them. */
/* eslint-disable @next/next/no-img-element */

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import {} from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import toast from "react-hot-toast";
import { fetchWithAuth } from "@/lib/api";
import {} from "../../../_lib/api/voice-api";
import ProviderLogo from "@/app/components/providers/display/ProviderLogo";
import {
  formatReasoningEffortLabel,
  reasoningOptionsForModel,
} from "../../../_lib/streaming/reasoning-options";
import type { TaskProgress } from "../../../_lib/streaming/task-progress";
import type { AgentMode } from "../../../_lib/api/agent-mode-api";
import type { Workspace } from "../../../_lib/workspace/workspace-api";
import DeepSpaceAgentModeMenu from "../DeepSpaceAgentModeMenu";
import DeepSpaceWorkspaceMenu from "../DeepSpaceWorkspaceMenu";
import {
  formatLineRangeLabel,
  type LineReviewComment,
} from "../../../_lib/modules/review-comments";
import DeepSpaceTaskPlanDrawer from "../../panels/DeepSpaceTaskPlanDrawer";
import DeepSpaceSkillReference from "../DeepSpaceSkillReference";
import DeepSpaceFileMentions from "../DeepSpaceFileMentions";
import DeepSpaceSlashMenu from "../DeepSpaceSlashMenu";
import {
  ASK_DEEPSPACE_EVENT,
  insertSelectionIntoQuery,
  type AskDeepSeekDetail,
} from "../../../_lib/modules/ask-selection";

import {
  ReasoningEffort,
  DeepSpaceComposerProps,
  ComposerExtractionStatus,
  ComposerAttachment,
  AttachmentTooltipKind,
  ActiveAttachmentTooltip,
  DeepSpaceRuntimePhase,
  getAttachmentTooltipPosition,
  resizeComposerTextarea,
} from "./composer-shared";

export function useComposerController({
  showScrollToLatest = false,
  onScrollToLatest,
  conversationId,
  promptHistory = [],
  query,
  isStreaming,
  showActiveResponseControls,
  onQueryChange,
  onSubmit,
  editingQueuedTurnId = null,
  onEditQueuedTurn,
  onCancelQueueEdit,
  onSaveQueueEdit,
  onStop,
  stopping = false,
  taskProgress = null,
  onSteer,
  queuedTurns = [],
  queuePaused = false,
  queueAction = null,
  onCancelQueuedTurn,
  onSteerQueuedTurn,
  onResumeQueue,
  onRetryFailedTurn,
  resumableCheckpoint = null,
  onResumeCheckpoint,
  onDismissCheckpoint,
  onOpenHandoff,
  reviewComments = [],
  onRemoveReviewComment,
  onClearReviewComments,
  changedFiles = [],
  onOpenFileDiff,
  modelName,
  selectedProviderId = null,
  reasoningEffort = null,
  onReasoningEffortChange,
  availableModels = [],
  onModelSelect,
  contextUsedTokens = null,
  contextLimit = null,
  contextRemainingTokens = null,
  safeRemainingTokens = null,
  sessionTotalTokens = null,
  requestInputTokens = null,
  requestOutputTokens = null,
  requestInputTokensSource = null,
  requestOutputTokensSource = null,
  liveTokensPerSecond = null,
  reservedOutputTokens = null,
  maxOutputTokens = null,
  contextStatus = null,
  contextCompacted = false,
  contextEpoch = null,
  contextEpochReason = null,
  contextSourceUpdates = [],
  userVisibleInputTokens = null,
  userVisibleOutputTokens = null,
  conversationVisibleTokens = null,
  promptCacheMode = null,
  promptCacheEligible = false,
  promptCacheStatus = null,
  systemContextTokens = null,
  toolSchemaTokens = null,
  toolResultTokens = null,
  toolCallRequired = null,
  toolCallingSupported = null,
  toolRequirementSatisfied = null,
  toolCallRecoveryRetries = null,
  toolSchemaNames = [],
  toolChoiceHistory = [],
  adaptiveHistoryBudgetTokens = null,
  adaptiveToolResultBudgetTokens = null,
  uncachedInputTokens = null,
  providerUsage = null,
  providerUsageScope = null,
  providerUsageRoundCount = null,
  providerTurnUsage = null,
  sessionStats = null,
  tokenCategorySource = null,
  runtimePhase = "idle",
  activeToolName = null,
  hasRuntimeError = false,
  planModeActive = false,
  onPlanModeChange,
  sandboxMode = null,
  sandboxEffectiveMode = null,
  sandboxModeLimited = false,
  sandboxModeLimitReason = null,
  onSandboxModeChange,
  workspaces = [],
  workspace = null,
  onWorkspaceChange,
  onCreateWorkspace,
  onDeleteWorkspace,
  creatingWorkspace = false,
  agentModes = [],
  agentMode = null,
  defaultAgentMode,
  onAgentModeChange,
  agentTreeOpen = false,
  sidePanelOpen = false,
  modelSelectionMode = "manual",
  onModelSelectionModeChange,
  onAgentTreeToggle,
  onSidePanelToggle,
  dockedPrompt,
}: DeepSpaceComposerProps) {
  const shouldShowActiveResponseControls = showActiveResponseControls ?? isStreaming;
  const reduceMotion = useReducedMotion();
  const [modelDropdownOpen, setModelDropdownOpen] = useState(false);
  const [composerSelectionStart, setComposerSelectionStart] = useState<number | null>(null);
  const [modelSearch, setModelSearch] = useState("");
  const [modelGroupExpansion, setModelGroupExpansion] = useState<{
    search: string;
    providerId: string | null;
  } | null>(null);
  const [reasoningDropdownOpen, setReasoningDropdownOpen] = useState(false);
  const [sandboxDropdownOpen, setSandboxDropdownOpen] = useState(false);
  const [actionsMenuOpen, setActionsMenuOpen] = useState(false);
  const actionsMenuRef = useRef<HTMLDivElement | null>(null);
  const [queueSplitMenuOpen, setQueueSplitMenuOpen] = useState(false);
  const queueSplitMenuRef = useRef<HTMLDivElement | null>(null);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [isRecordingVoice, setIsRecordingVoice] = useState(false);
  const [isTranscribingVoice, setIsTranscribingVoice] = useState(false);
  const [voiceLevels, setVoiceLevels] = useState<number[]>(() => Array(14).fill(0.18));
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [liveVoicePreview, setLiveVoicePreview] = useState("");
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const voiceChunksRef = useRef<Blob[]>([]);
  const voiceSocketRef = useRef<WebSocket | null>(null);
  const voiceProcessorRef = useRef<ScriptProcessorNode | null>(null);
  const voiceStreamRef = useRef<MediaStream | null>(null);
  const voiceBaseQueryRef = useRef("");
  const voiceCommittedRef = useRef("");
  const audioContextRef = useRef<AudioContext | null>(null);
  const voiceRafRef = useRef<number | null>(null);
  const voiceTimerRef = useRef<number | null>(null);
  const queryRef = useRef(query);
  queryRef.current = query;

  const { stopVoiceMeters, toggleVoiceDictation } = useComposerVoiceDictation({
    onQueryChange,
    actionsMenuOpen,
    actionsMenuRef,
    audioContextRef,
    isRecordingVoice,
    isTranscribingVoice,
    mediaRecorderRef,
    queryRef,
    queueSplitMenuOpen,
    queueSplitMenuRef,
    setActionsMenuOpen,
    setIsRecordingVoice,
    setIsTranscribingVoice,
    setLiveVoicePreview,
    setQueueSplitMenuOpen,
    setRecordingSeconds,
    setVoiceLevels,
    voiceBaseQueryRef,
    voiceChunksRef,
    voiceCommittedRef,
    voiceProcessorRef,
    voiceRafRef,
    voiceSocketRef,
    voiceStreamRef,
    voiceTimerRef,
  });

  useEffect(() => {
    if (!actionsMenuOpen && !queueSplitMenuOpen) return;
    const onMouseDown = (event: MouseEvent) => {
      if (
        actionsMenuOpen &&
        actionsMenuRef.current &&
        !actionsMenuRef.current.contains(event.target as Node)
      ) {
        setActionsMenuOpen(false);
      }
      if (
        queueSplitMenuOpen &&
        queueSplitMenuRef.current &&
        !queueSplitMenuRef.current.contains(event.target as Node)
      ) {
        setQueueSplitMenuOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActionsMenuOpen(false);
        setQueueSplitMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [actionsMenuOpen, queueSplitMenuOpen]);
  const selectedSandboxMode = sandboxMode ?? "workspace-write";
  const activeSandboxMode = sandboxEffectiveMode ?? selectedSandboxMode;
  const sandboxModeTooltip = sandboxModeLimited
    ? `Selected ${selectedSandboxMode}; active mode is ${activeSandboxMode} because ${sandboxModeLimitReason === "agent_mode" ? "this agent mode narrows access" : "deployment policy caps access"}`
    : `Active sandbox mode: ${activeSandboxMode}`;
  const [runtimeLegendOpen, setRuntimeLegendOpen] = useState(false);
  const [contextDialogOpen, setContextDialogOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState(false);
  const composerQueuedTurns = queuedTurns;
  const [fileMentionsOpen, setFileMentionsOpen] = useState(false);
  const [slashMenuOpen, setSlashMenuOpen] = useState(false);
  const [dismissedSlashPrefix, setDismissedSlashPrefix] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<ComposerAttachment[]>([]);
  const [activeAttachmentTooltip, setActiveAttachmentTooltip] =
    useState<ActiveAttachmentTooltip | null>(null);
  const priorQueueEditAttachmentsRef = useRef<ComposerAttachment[] | null>(null);
  const previousEditingQueueTurnRef = useRef<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const promptHistoryIndexRef = useRef<number | null>(null);
  const promptHistoryDraftRef = useRef<string | null>(null);
  const pendingHistoryCaretRef = useRef<number | null>(null);
  const [attachmentPreview, setAttachmentPreview] = useState<ComposerAttachment | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const uploadControllersRef = useRef<Record<string, AbortController>>({});
  const [libraryPickerOpen, setLibraryPickerOpen] = useState(false);
  const [libraryFiles, setLibraryFiles] = useState<
    Array<{
      id: string;
      name: string;
      content_type: string;
      size_bytes: number;
      extraction_status?: ComposerExtractionStatus | null;
    }>
  >([]);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);

  const focusComposer = useCallback(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus({ preventScroll: true });
    const cursor = textarea.value.length;
    textarea.setSelectionRange(cursor, cursor);
  }, []);

  const applyPromptHistoryEntry = useCallback(
    (value: string) => {
      if (query === value) {
        focusComposer();
        return;
      }
      pendingHistoryCaretRef.current = value.length;
      onQueryChange(value);
    },
    [focusComposer, onQueryChange, query],
  );

  useLayoutEffect(() => {
    const pendingCaret = pendingHistoryCaretRef.current;
    const textarea = textareaRef.current;
    if (pendingCaret === null || !textarea) return;
    const cursor = Math.min(pendingCaret, textarea.value.length);
    textarea.focus({ preventScroll: true });
    textarea.setSelectionRange(cursor, cursor);
    pendingHistoryCaretRef.current = null;
  }, [query]);

  useEffect(() => {
    promptHistoryIndexRef.current = null;
    promptHistoryDraftRef.current = null;
    pendingHistoryCaretRef.current = null;
  }, [conversationId]);

  const handleComposerKeyDown = useCallback(
    (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
      const isHistoryKey = event.key === "ArrowUp" || event.key === "ArrowDown";
      if (!isHistoryKey) {
        if (promptHistoryIndexRef.current !== null) {
          promptHistoryIndexRef.current = null;
          promptHistoryDraftRef.current = null;
        }
      } else if (
        event.shiftKey ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.nativeEvent.isComposing
      ) {
        promptHistoryIndexRef.current = null;
        promptHistoryDraftRef.current = null;
      } else if (promptHistoryIndexRef.current !== null) {
        const hasSelection =
          event.currentTarget.selectionStart !== event.currentTarget.selectionEnd;
        if (
          event.key === "ArrowUp" &&
          !hasSelection &&
          !editingQueuedTurnId &&
          !slashMenuOpen &&
          !fileMentionsOpen
        ) {
          if (promptHistory.length > 0) {
            event.preventDefault();
            const index = Math.max(0, promptHistoryIndexRef.current - 1);
            promptHistoryIndexRef.current = index;
            applyPromptHistoryEntry(promptHistory[index]);
            return true;
          }
        } else if (
          event.key === "ArrowDown" &&
          !hasSelection &&
          !slashMenuOpen &&
          !fileMentionsOpen
        ) {
          event.preventDefault();
          const index = promptHistoryIndexRef.current + 1;
          if (index >= promptHistory.length) {
            promptHistoryIndexRef.current = null;
            const draft = promptHistoryDraftRef.current ?? "";
            promptHistoryDraftRef.current = null;
            applyPromptHistoryEntry(draft);
          } else {
            promptHistoryIndexRef.current = index;
            applyPromptHistoryEntry(promptHistory[index]);
          }
          return true;
        }
      } else if (
        !editingQueuedTurnId &&
        !slashMenuOpen &&
        !fileMentionsOpen &&
        promptHistory.length > 0 &&
        event.key === "ArrowUp" &&
        event.currentTarget.selectionStart === event.currentTarget.selectionEnd &&
        (query.trim() === "" || event.currentTarget.selectionStart === 0)
      ) {
        event.preventDefault();
        promptHistoryDraftRef.current = query;
        const index = promptHistory.length - 1;
        promptHistoryIndexRef.current = index;
        applyPromptHistoryEntry(promptHistory[index]);
        return true;
      }

      return false;
    },
    [
      applyPromptHistoryEntry,
      editingQueuedTurnId,
      fileMentionsOpen,
      promptHistory,
      query,
      slashMenuOpen,
    ],
  );

  const anyComposerPopoverOpen =
    actionsMenuOpen ||
    sandboxDropdownOpen ||
    modelDropdownOpen ||
    reasoningDropdownOpen ||
    runtimeLegendOpen ||
    contextDialogOpen ||
    queueSplitMenuOpen ||
    slashMenuOpen ||
    fileMentionsOpen;

  const showAttachmentTooltip = (
    kind: AttachmentTooltipKind,
    id: string,
    label: string,
    anchor: HTMLButtonElement,
  ) => {
    const hasOpenOverlay =
      anyComposerPopoverOpen ||
      anchor.getAttribute("aria-expanded") === "true" ||
      (typeof document !== "undefined" &&
        Boolean(document.querySelector('[role="menu"], [role="dialog"]')));
    if (hasOpenOverlay) {
      setActiveAttachmentTooltip(null);
      return;
    }
    setActiveAttachmentTooltip({
      kind,
      id,
      label,
      anchor,
      ...getAttachmentTooltipPosition(anchor),
    });
  };

  useEffect(() => {
    const anchor = activeAttachmentTooltip?.anchor;
    if (!anchor) return;

    const reposition = () => {
      setActiveAttachmentTooltip((current) =>
        current?.anchor === anchor
          ? { ...current, ...getAttachmentTooltipPosition(anchor) }
          : current,
      );
    };
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [activeAttachmentTooltip?.anchor]);

  useEffect(() => {
    const previousId = previousEditingQueueTurnRef.current;
    if (editingQueuedTurnId && !previousId) {
      // Preserve any unrelated composer attachments while the queued prompt
      // is in the editor. Attachments already on the queued turn stay in place.
      priorQueueEditAttachmentsRef.current = attachments;
      setAttachments([]);
    } else if (!editingQueuedTurnId && previousId) {
      setAttachments(priorQueueEditAttachmentsRef.current ?? []);
      priorQueueEditAttachmentsRef.current = null;
    }
    previousEditingQueueTurnRef.current = editingQueuedTurnId ?? null;
  }, [attachments, editingQueuedTurnId]);

  useLayoutEffect(() => {
    const textarea = textareaRef.current;
    if (textarea) resizeComposerTextarea(textarea);
  }, [query]);

  // "Ask DeepSeek" adds the selected passage as a quote. It never submits.
  useEffect(() => {
    const handleAskDeepSeek = (event: Event) => {
      const detail = (event as CustomEvent<AskDeepSeekDetail>).detail;
      if (!detail?.text) return;

      const textarea = textareaRef.current;
      const focused = typeof document !== "undefined" && document.activeElement === textarea;
      const result = insertSelectionIntoQuery(query, detail.text, {
        start: focused ? (textarea?.selectionStart ?? null) : null,
        end: focused ? (textarea?.selectionEnd ?? null) : null,
      });

      if (!result.inserted) {
        textarea?.focus();
        return;
      }

      onQueryChange(result.query);
      setComposerSelectionStart(result.cursor);
      requestAnimationFrame(() => {
        const target = textareaRef.current;
        if (!target) return;
        target.focus();
        target.setSelectionRange(result.cursor, result.cursor);
        resizeComposerTextarea(target);
      });
    };

    window.addEventListener(ASK_DEEPSPACE_EVENT, handleAskDeepSeek);
    return () => window.removeEventListener(ASK_DEEPSPACE_EVENT, handleAskDeepSeek);
  }, [onQueryChange, query]);

  // The native Ask DeepSeek item is offered only while a composer exists to
  // receive the quoted passage.
  useEffect(() => {
    const bridge = window.electron?.contextMenu;
    if (!bridge?.setAskDeepSeekAvailable) return;
    bridge.setAskDeepSeekAvailable(true);
    return () => bridge.setAskDeepSeekAvailable?.(false);
  }, []);

  // Handle @file mentions - detect @ trigger and manage popup
  useEffect(() => {
    const textBeforeCursor = query.slice(0, composerSelectionStart ?? query.length);
    const atMatch = textBeforeCursor.match(/@([^\s@]*)$/);
    const hasAtTrigger = atMatch !== null;

    if (hasAtTrigger && conversationId && !editingQueuedTurnId) {
      setFileMentionsOpen(true);
    } else {
      setFileMentionsOpen(false);
    }

    const slashMatch = textBeforeCursor.match(/^\/([^\s]*)$/);
    if (slashMatch && !editingQueuedTurnId && textBeforeCursor !== dismissedSlashPrefix) {
      setSlashMenuOpen(true);
    } else {
      setSlashMenuOpen(false);
      if (!slashMatch) {
        setDismissedSlashPrefix(null);
      }
    }
  }, [query, composerSelectionStart, conversationId, editingQueuedTurnId, dismissedSlashPrefix]);

  useEffect(() => {
    if (!editingQueuedTurnId) return;
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.focus();
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);
  }, [editingQueuedTurnId]);

  const pasteFromClipboard = async () => {
    if (!conversationId || editingQueuedTurnId) return;
    const clipboard = navigator.clipboard;
    if (!clipboard?.read) {
      setAttachmentError(
        "This browser does not let the page read the clipboard. Press Ctrl+V instead.",
      );
      return;
    }
    try {
      const items = await clipboard.read();
      for (const item of items) {
        const type = item.types.find((entry) => entry.startsWith("image/"));
        if (!type) continue;
        const blob = await item.getType(type);
        const name = type === "image/png" ? "clipboard.png" : `clipboard.${type.split("/")[1]}`;
        await importAttachments([new File([blob], name, { type })]);
        setAttachmentError(null);
        return;
      }
      const text = await clipboard.readText();
      if (text) {
        onQueryChange(`${query}${query ? "\n" : ""}${text}`.slice(0, 4000));
        setAttachmentError(null);
        return;
      }
      setAttachmentError("The clipboard holds nothing to paste.");
    } catch {
      setAttachmentError(
        "The clipboard could not be read. Press Ctrl+V to paste into the message.",
      );
    }
  };

  const importAttachments = async (input: FileList | File[]) => {
    if (!conversationId || editingQueuedTurnId) return;
    const allFiles = Array.from(input);
    const invalid = allFiles.filter(
      (file) => !file.name || file.size <= 0 || file.size > 25 * 1024 * 1024,
    );
    if (invalid.length)
      setAttachmentError(
        "Files must have content and be 25 MB or smaller. Unsupported types are safely rejected by Library.",
      );
    const files = allFiles
      .filter((file) => file.name && file.size > 0 && file.size <= 25 * 1024 * 1024)
      .slice(0, Math.max(0, 10 - attachments.length));
    for (const file of files) {
      const localId = crypto.randomUUID();
      const previewUrl = file.type.startsWith("image/") ? URL.createObjectURL(file) : undefined;
      const controller = new AbortController();
      uploadControllersRef.current[localId] = controller;
      setAttachments((current) => [
        ...current,
        {
          id: localId,
          name: file.name,
          type: file.type,
          size: file.size,
          previewUrl,
          status: "uploading",
          loaded: 0,
          file,
        },
      ]);
      try {
        let targetName = file.name;
        let created = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
          method: "POST",
          body: JSON.stringify({
            name: targetName,
            size_bytes: file.size,
            content_type: file.type || "application/octet-stream",
          }),
          timeoutMs: 30_000,
          _suppressGlobalErrorToast: true,
        })) as Response;
        if (created.status === 409) {
          const dotIdx = targetName.lastIndexOf(".");
          const stem = dotIdx > 0 ? targetName.slice(0, dotIdx) : targetName;
          const ext = dotIdx > 0 ? targetName.slice(dotIdx) : "";
          targetName = `${stem}-${Date.now().toString(36)}${ext}`;
          created = (await fetchWithAuth(`/deepspace/library/${conversationId}/uploads`, {
            method: "POST",
            body: JSON.stringify({
              name: targetName,
              size_bytes: file.size,
              content_type: file.type || "application/octet-stream",
            }),
            timeoutMs: 30_000,
            _suppressGlobalErrorToast: true,
          })) as Response;
        }
        if (!created.ok) throw new Error("Library could not accept this file.");
        let upload = (await created.json()) as {
          id: string;
          chunk_size: number;
          total_chunks: number;
          received_chunks: number[];
          status: string;
          file_id?: string | null;
          extraction_status?: ComposerExtractionStatus | null;
          checksum_sha256?: string | null;
          content_ref?: { sha256?: string; size_bytes?: number } | null;
          error?: string | null;
        };
        for (let index = 0; index < upload.total_chunks; index += 1) {
          if (upload.received_chunks.includes(index)) continue;
          const chunk = file.slice(
            index * upload.chunk_size,
            Math.min(file.size, (index + 1) * upload.chunk_size),
          );
          const response = (await fetchWithAuth(
            `/deepspace/library/${conversationId}/uploads/${upload.id}/chunks/${index}`,
            { method: "PUT", body: chunk, signal: controller.signal, timeoutMs: 120_000 },
          )) as Response;
          if (!response.ok) throw new Error("A secure upload chunk was rejected.");
          upload = await response.json();
          setAttachments((current) =>
            current.map((item) =>
              item.id === localId
                ? {
                    ...item,
                    uploadId: upload.id,
                    loaded: Math.min(file.size, (index + 1) * upload.chunk_size),
                  }
                : item,
            ),
          );
        }
        const complete = (await fetchWithAuth(
          `/deepspace/library/${conversationId}/uploads/${upload.id}/complete`,
          { method: "POST", timeoutMs: 15_000 },
        )) as Response;
        if (!complete.ok) throw new Error("Library could not process this file.");
        upload = await complete.json();
        setAttachments((current) =>
          current.map((item) => (item.id === localId ? { ...item, status: "processing" } : item)),
        );
        for (let attempt = 0; attempt < 180 && upload.status !== "completed"; attempt += 1) {
          if (upload.status === "failed" || upload.status === "cancelled")
            throw new Error(upload.error || "Library processing failed.");
          await new Promise((resolve) => window.setTimeout(resolve, 1000));
          const status = (await fetchWithAuth(
            `/deepspace/library/${conversationId}/uploads/${upload.id}`,
            { timeoutMs: 8_000 },
          )) as Response;
          if (!status.ok) throw new Error("Library upload status is unavailable.");
          upload = await status.json();
        }
        if (upload.status !== "completed" || !upload.file_id)
          throw new Error("The file is still processing. Please try again shortly.");
        setAttachments((current) =>
          current.map((item) =>
            item.id === localId
              ? {
                  ...item,
                  id: upload.file_id!,
                  status: "ready",
                  extractionStatus: upload.extraction_status ?? null,
                  checksumSha256: upload.checksum_sha256 ?? null,
                  contentRef: upload.content_ref ?? null,
                }
              : item,
          ),
        );
        if (upload.extraction_status?.state === "processing" && upload.file_id) {
          const uploadId = upload.id;
          const fileId = upload.file_id;
          // Keep the attachment sendable as soon as the private file exists.
          // Track optional OCR in the background so the composer never waits
          // for a parser to finish before allowing a vision/file request.
          void (async () => {
            for (let attempt = 0; attempt < 90; attempt += 1) {
              await new Promise((resolve) => window.setTimeout(resolve, 2_000));
              try {
                const response = (await fetchWithAuth(
                  `/deepspace/library/${conversationId}/uploads/${uploadId}`,
                  { timeoutMs: 8_000 },
                )) as Response;
                if (!response.ok) break;
                const latest = (await response.json()) as {
                  extraction_status?: ComposerExtractionStatus | null;
                };
                const extractionStatus = latest.extraction_status ?? null;
                setAttachments((current) =>
                  current.map((item) =>
                    item.id === fileId ? { ...item, extractionStatus } : item,
                  ),
                );
                if (extractionStatus?.state !== "processing") break;
              } catch {
                break;
              }
            }
          })();
        }
        window.dispatchEvent(
          new CustomEvent("deepspace-library-updated", { detail: { conversationId } }),
        );
      } catch (error) {
        const cancelled = controller.signal.aborted;
        setAttachments((current) =>
          current.map((item) =>
            item.id === localId
              ? {
                  ...item,
                  status: "error",
                  error: cancelled
                    ? "Upload cancelled."
                    : error instanceof Error
                      ? error.message
                      : "Upload failed.",
                }
              : item,
          ),
        );
      } finally {
        delete uploadControllersRef.current[localId];
      }
    }
  };
  const cancelAttachment = async (item: ComposerAttachment) => {
    uploadControllersRef.current[item.id]?.abort();
    if (item.uploadId && conversationId)
      await fetchWithAuth(`/deepspace/library/${conversationId}/uploads/${item.uploadId}/cancel`, {
        method: "POST",
        timeoutMs: 15_000,
      });
  };
  const retryAttachment = (item: ComposerAttachment) => {
    removeAttachment(item.id);
    if (item.file) void importAttachments([item.file]);
  };
  const openLibraryPicker = async () => {
    if (!conversationId || editingQueuedTurnId) return;
    const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/entries`, {
      timeoutMs: 8_000,
    })) as Response;
    if (response.ok)
      setLibraryFiles(((await response.json()) as { files: typeof libraryFiles }).files ?? []);
    setLibraryPickerOpen(true);
  };
  const attachLibraryFile = (file: {
    id: string;
    name: string;
    content_type: string;
    size_bytes: number;
    extraction_status?: ComposerExtractionStatus | null;
  }) => {
    setAttachments((current) =>
      current.some((item) => item.id === file.id) || current.length >= 10
        ? current
        : [
            ...current,
            {
              ...file,
              type: file.content_type,
              size: file.size_bytes,
              status: "ready",
              extractionStatus: file.extraction_status ?? null,
            },
          ],
    );
    setLibraryPickerOpen(false);
  };

  const handleFileMentionSelect = (path: string) => {
    // Replace the @... part with the selected path
    const cursorPos = composerSelectionStart ?? query.length;
    const textBeforeCursor = query.slice(0, cursorPos);
    const atMatch = textBeforeCursor.match(/@([^\s@]*)$/);
    if (atMatch) {
      const atIndex = textBeforeCursor.lastIndexOf("@");
      const newQuery = query.slice(0, atIndex) + path + " " + query.slice(cursorPos);
      onQueryChange(newQuery);
      // Move cursor to after the inserted path
      setTimeout(() => {
        const textarea = textareaRef.current;
        if (textarea) {
          const newCursorPos = atIndex + path.length + 1;
          textarea.setSelectionRange(newCursorPos, newCursorPos);
          textarea.focus();
        }
      }, 0);
    }
    setFileMentionsOpen(false);
    setComposerSelectionStart(null);
  };

  const removeAttachment = (id: string) =>
    setAttachments((current) => {
      const removed = current.find((item) => item.id === id);
      if (removed?.previewUrl) URL.revokeObjectURL(removed.previewUrl);
      return current.filter((item) => item.id !== id);
    });
  const submitWithAttachments = async () => {
    const ready = attachments.filter((item) => item.status === "ready");
    if (attachments.some((item) => item.status === "uploading" || item.status === "processing"))
      return;
    if (editingQueuedTurnId) {
      await onSaveQueueEdit?.(editingQueuedTurnId, query);
      focusComposer();
      return;
    }
    const trimmed = query.trim();
    if (ready.length === 0 && /^\/btw(?:\s|$)/i.test(trimmed)) {
      window.dispatchEvent(
        new CustomEvent("deepspace:btw-open", {
          detail: { question: trimmed.slice(4).trim() },
        }),
      );
      onQueryChange("");
      focusComposer();
      return;
    }
    if (
      conversationId &&
      ready.length === 0 &&
      /^\/(compact|help|permission|perm|goal|plan|persona|skills|export|feedback)(?:\s|$)/i.test(
        trimmed,
      )
    ) {
      const res = await fetchWithAuth(
        `/host/chats/${encodeURIComponent(conversationId)}/slash-command`,
        {
          method: "POST",
          body: JSON.stringify({ input: trimmed }),
        },
      );
      const data = (await res.json().catch(() => null)) as {
        success?: boolean;
        message?: string;
        continue_conversation?: boolean;
      } | null;
      if (res.ok && data?.success) {
        toast.success(data.message || "Command executed.");
      } else {
        toast.error(data?.message || "Slash command failed.");
      }
      if (!data?.continue_conversation) {
        onQueryChange("");
        focusComposer();
        return;
      }
    }
    promptHistoryIndexRef.current = null;
    promptHistoryDraftRef.current = null;
    pendingHistoryCaretRef.current = null;
    onSubmit(ready.map((item) => item.id));
    setAttachments([]);
    focusComposer();
  };
  const dropdownRef = useRef<HTMLDivElement | null>(null);
  const sandboxRef = useRef<HTMLDivElement | null>(null);
  const reasoningDropdownRef = useRef<HTMLDivElement | null>(null);
  const runtimeLegendRef = useRef<HTMLDivElement | null>(null);
  const contextDialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (dropdownRef.current && !dropdownRef.current.contains(target)) {
        setModelDropdownOpen(false);
        setModelSearch("");
      }
      if (sandboxRef.current && !sandboxRef.current.contains(target)) {
        setSandboxDropdownOpen(false);
      }
      if (reasoningDropdownRef.current && !reasoningDropdownRef.current.contains(target)) {
        setReasoningDropdownOpen(false);
      }
      if (runtimeLegendRef.current && !runtimeLegendRef.current.contains(target)) {
        setRuntimeLegendOpen(false);
      }
      if (contextDialogRef.current && !contextDialogRef.current.contains(target)) {
        setContextDialogOpen(false);
      }
    };
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setModelDropdownOpen(false);
      setSandboxDropdownOpen(false);
      setReasoningDropdownOpen(false);
      setRuntimeLegendOpen(false);
      setContextDialogOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleEscape);
    };
  }, []);

  const visualPhase: DeepSpaceRuntimePhase = hasRuntimeError
    ? "error"
    : runtimePhase === "idle" && query.trim()
      ? "typing"
      : runtimePhase;
  const toolKind = /search|web|searx|browse/i.test(activeToolName ?? "")
    ? "web"
    : /note[_-]?read|read|fetch|load|inspect/i.test(activeToolName ?? "")
      ? "read"
      : /note[_-]?write|write|insert|update|append/i.test(activeToolName ?? "")
        ? "write"
        : "default";
  const contextRatio =
    contextLimit && contextLimit > 0
      ? Math.min(1, Math.max(0, (contextUsedTokens ?? 0) / contextLimit))
      : 0;
  const hasContextLimit = Boolean(contextLimit && contextLimit > 0);
  const providerUsageAvailable = providerUsage?.usage_source === "provider";
  const providerTurnUsageAvailable = providerTurnUsage?.usage_source === "provider";
  const providerUsageScopeLabel =
    providerUsageScope === "latest_reported_round"
      ? "latest reported model round"
      : providerUsageScope === "turn_total"
        ? "whole turn"
        : "not reported";
  const tokenCategorySourceLabel =
    tokenCategorySource === "serialized_request_estimate"
      ? "local serialized estimate"
      : tokenCategorySource || "unavailable";
  const adaptiveBudgetLabel = (value: number | null | undefined) =>
    typeof value === "number" && Number.isFinite(value) ? value.toLocaleString() : "not allocated";
  const runtimeStyle = {
    "--deepspace-context-ratio": contextRatio,
    "--deepspace-context-hue": Math.round(155 - contextRatio * 155),
    // Keep animation timing stable while tokens arrive. Changing duration on
    // every streamed token restarts the compositor timeline and appears as
    // border jitter/blinking on slower devices.
    "--deepspace-receive-duration": "1.2s",
  } as CSSProperties;

  const borderHighlight = "border-transparent shadow-[0_0_15px_rgba(16,185,129,0.18)]";

  const shellPadding = "p-2.5 sm:p-3";
  const composerShell = `bg-surface-1/35 backdrop-blur-md border transition-[box-shadow,background-color,border-color] duration-300 ${
    visualPhase === "idle" || visualPhase === "typing"
      ? borderHighlight
      : visualPhase === "error"
        ? "border-red-400/55 shadow-[0_0_24px_rgba(248,113,113,0.16)]"
        : "border-transparent shadow-[0_0_24px_rgba(34,211,238,0.12)]"
  }`;
  const textareaClass =
    "min-h-[52px] rounded-[1rem] bg-transparent px-3 py-2 text-[14px] leading-6";
  const pillClass =
    "theme-pill !rounded-[0.5rem] h-8 border-primary/15 bg-primary/5 px-2.5 text-[10px] font-semibold tracking-wide";
  const normalizedModelSearch = modelSearch.trim().toLocaleLowerCase();
  const selectedModelMetadata = selectedProviderId
    ? availableModels.find(
        (model) => model.modelName === modelName && model.providerId === selectedProviderId,
      )
    : availableModels.find((model) => model.modelName === modelName);
  const filteredModels = useMemo(
    () =>
      availableModels.filter((model) => {
        if (!normalizedModelSearch) return true;
        return [
          model.displayName,
          model.modelName,
          model.providerName,
          model.providerType,
          model.providerId,
          model.quantization,
        ]
          .filter(Boolean)
          .some((value) => String(value).toLocaleLowerCase().includes(normalizedModelSearch));
      }),
    [availableModels, normalizedModelSearch],
  );
  const providerGroups = useMemo(() => {
    const groups = new Map<
      string,
      {
        providerId: string;
        providerName: string;
        providerType?: string;
        models: typeof filteredModels;
      }
    >();

    for (const model of filteredModels) {
      const group = groups.get(model.providerId);
      if (group) {
        group.models.push(model);
      } else {
        groups.set(model.providerId, {
          providerId: model.providerId,
          providerName:
            model.providerName?.trim() || model.providerType?.trim() || model.providerId,
          providerType: model.providerType,
          models: [model],
        });
      }
    }

    const collator = new Intl.Collator("en", { sensitivity: "base", numeric: true });
    return Array.from(groups.values())
      .map((group) => ({
        ...group,
        models: [...group.models].sort(
          (left, right) =>
            collator.compare(left.displayName, right.displayName) ||
            collator.compare(left.modelName, right.modelName),
        ),
      }))
      .sort(
        (left, right) =>
          collator.compare(left.providerName, right.providerName) ||
          collator.compare(left.providerId, right.providerId),
      );
  }, [filteredModels]);
  const defaultExpandedProviderId = providerGroups[0]?.providerId ?? null;
  const expandedProviderId =
    modelGroupExpansion?.search === normalizedModelSearch &&
    (modelGroupExpansion.providerId === null ||
      providerGroups.some((group) => group.providerId === modelGroupExpansion.providerId))
      ? modelGroupExpansion.providerId
      : defaultExpandedProviderId;
  const reasoningOptions = reasoningOptionsForModel(selectedModelMetadata);
  const formatReasoningEffort = formatReasoningEffortLabel;
  const effortColor = (effort: ReasoningEffort | null) =>
    effort === "low"
      ? "bg-emerald-400"
      : effort === "medium"
        ? "bg-cyan-400"
        : effort === "high"
          ? "bg-fuchsia-400"
          : effort
            ? "bg-amber-400"
            : "bg-white/30";
  return {
    actionsMenuOpen,
    actionsMenuRef,
    activeAttachmentTooltip,
    activeSandboxMode,
    adaptiveBudgetLabel,
    adaptiveHistoryBudgetTokens,
    adaptiveToolResultBudgetTokens,
    agentMode,
    agentModes,
    agentTreeOpen,
    anyComposerPopoverOpen,
    attachLibraryFile,
    attachmentError,
    attachmentPreview,
    attachments,
    availableModels,
    cameraInputRef,
    cancelAttachment,
    changedFiles,
    composerQueuedTurns,
    composerSelectionStart,
    composerShell,
    contextCompacted,
    contextDialogOpen,
    contextDialogRef,
    contextEpoch,
    contextEpochReason,
    contextLimit,
    contextRatio,
    contextRemainingTokens,
    contextSourceUpdates,
    contextStatus,
    contextUsedTokens,
    conversationId,
    conversationVisibleTokens,
    creatingWorkspace,
    defaultAgentMode,
    dockedPrompt,
    dropdownRef,
    editingQueuedTurnId,
    effortColor,
    expandedProviderId,
    fileInputRef,
    fileMentionsOpen,
    formatReasoningEffort,
    handleComposerKeyDown,
    handleFileMentionSelect,
    hasContextLimit,
    importAttachments,
    isRecordingVoice,
    isStreaming,
    isTranscribingVoice,
    libraryFiles,
    libraryPickerOpen,
    liveTokensPerSecond,
    liveVoicePreview,
    maxOutputTokens,
    modelDropdownOpen,
    modelName,
    modelSearch,
    modelSelectionMode,
    normalizedModelSearch,
    onAgentModeChange,
    onAgentTreeToggle,
    onCancelQueueEdit,
    onCancelQueuedTurn,
    onClearReviewComments,
    onCreateWorkspace,
    onDeleteWorkspace,
    onDismissCheckpoint,
    onEditQueuedTurn,
    onModelSelect,
    onModelSelectionModeChange,
    onOpenFileDiff,
    onOpenHandoff,
    onPlanModeChange,
    onQueryChange,
    onReasoningEffortChange,
    onRemoveReviewComment,
    onResumeCheckpoint,
    onResumeQueue,
    onRetryFailedTurn,
    onSandboxModeChange,
    onScrollToLatest,
    onSidePanelToggle,
    onSteer,
    onSteerQueuedTurn,
    onStop,
    onWorkspaceChange,
    openLibraryPicker,
    pasteFromClipboard,
    pendingHistoryCaretRef,
    pillClass,
    planModeActive,
    promptCacheEligible,
    promptCacheMode,
    promptCacheStatus,
    promptHistoryDraftRef,
    promptHistoryIndexRef,
    providerGroups,
    providerTurnUsage,
    providerTurnUsageAvailable,
    providerUsage,
    providerUsageAvailable,
    providerUsageRoundCount,
    providerUsageScopeLabel,
    query,
    queueAction,
    queuePaused,
    queueSplitMenuOpen,
    queueSplitMenuRef,
    reasoningDropdownOpen,
    reasoningDropdownRef,
    reasoningEffort,
    reasoningOptions,
    recordingSeconds,
    reduceMotion,
    removeAttachment,
    requestInputTokens,
    requestInputTokensSource,
    requestOutputTokens,
    requestOutputTokensSource,
    reservedOutputTokens,
    resumableCheckpoint,
    retryAttachment,
    reviewComments,
    reviewOpen,
    runningAction,
    runtimeLegendOpen,
    runtimeLegendRef,
    runtimeStyle,
    safeRemainingTokens,
    sandboxDropdownOpen,
    sandboxEffectiveMode,
    sandboxMode,
    sandboxModeLimitReason,
    sandboxModeLimited,
    sandboxModeTooltip,
    sandboxRef,
    selectedModelMetadata,
    selectedProviderId,
    sessionStats,
    sessionTotalTokens,
    setActionsMenuOpen,
    setActiveAttachmentTooltip,
    setAttachmentError,
    setAttachmentPreview,
    setComposerSelectionStart,
    setContextDialogOpen,
    setDismissedSlashPrefix,
    setFileMentionsOpen,
    setLibraryPickerOpen,
    setModelDropdownOpen,
    setModelGroupExpansion,
    setModelSearch,
    setQueueSplitMenuOpen,
    setReasoningDropdownOpen,
    setReviewOpen,
    setRunningAction,
    setRuntimeLegendOpen,
    setSandboxDropdownOpen,
    setSlashMenuOpen,
    shellPadding,
    shouldShowActiveResponseControls,
    showAttachmentTooltip,
    showScrollToLatest,
    sidePanelOpen,
    slashMenuOpen,
    stopping,
    submitWithAttachments,
    systemContextTokens,
    taskProgress,
    textareaClass,
    textareaRef,
    toggleVoiceDictation,
    tokenCategorySourceLabel,
    toolCallRecoveryRetries,
    toolCallRequired,
    toolCallingSupported,
    toolChoiceHistory,
    toolKind,
    toolRequirementSatisfied,
    toolResultTokens,
    toolSchemaNames,
    toolSchemaTokens,
    uncachedInputTokens,
    userVisibleInputTokens,
    userVisibleOutputTokens,
    visualPhase,
    voiceLevels,
    workspace,
    workspaces,
  };
}
