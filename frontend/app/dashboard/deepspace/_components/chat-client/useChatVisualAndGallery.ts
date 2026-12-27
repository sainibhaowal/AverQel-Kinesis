"use client";
import { customProviderReasoningOptions } from "./chat-client-shared";
import type { DeepSpaceMessage } from "../../_lib/streaming/deepspace-stream";
type ComposerModelOption = {
  providerId: string;
  providerName: string;
  providerType: string;
  modelName: string;
  displayName: string;
  contextWindow?: number | null;
  contextWindowSource?: string | null;
  isPreferred?: boolean;
};

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect } from "react";
import { createPortal } from "react-dom";
import toast from "react-hot-toast";
import { usePathname } from "next/navigation";
import { useAuth } from "@/app/context/AuthContext";
import { hasAdminRole } from "@/lib/auth/roles";

import {} from "lucide-react";
import ChatSidebar from "@/app/components/dashboard/ChatSidebar";
import DeepSpaceJobsPanel from "../panels/DeepSpaceJobsPanel";
import DeepSpaceAgentTeamPanel from "../panels/DeepSpaceAgentTeamPanel";
import DeepSpaceWorkflowEditor from "../workspace/DeepSpaceWorkflowEditor";
import { WorkflowsTab, TrajectoryTab, DeliverablesTab } from "../panels/DeepSpaceSidePanel";
import { fetchWithAuth } from "@/lib/api";
import { connectMarketplaceEntry, getMCPServer } from "@/lib/domain/mcp-api";
import {
  chooseModel,
  letDeepSpaceChoose,
  readConversationModel,
} from "../../_lib/streaming/model-selection";
import { useRealtimeEvents } from "@/lib/domain/realtime";
import { saveMCPActiveContext } from "@/lib/domain/mcp-context";
import {
  listProviders,
  listProviderModels,
  refreshProviderModels,
  listAssignments,
} from "@/lib/domain/providers-api";
import type { ProviderConfig, ModelReasoningCapabilities } from "@/lib/domain/providers-api";

import { useDeepSpaceStream } from "../../_hooks/useDeepSpaceStream";
import { useDeepSpaceThreadAutoFollow } from "../../_hooks/useDeepSpaceThreadAutoFollow";
import {} from "../../_lib/deepspace-thread";
import { shouldRefreshModelMetadata } from "../../_lib/streaming/reasoning-options";
import { taskProgressFromTimeline } from "../../_lib/streaming/task-progress";
import { apiResponseError, fetchWithSingle503Retry } from "../../_lib/api/queue-api";
import type { ReasoningEffort } from "../../_lib/streaming/reasoning-options";
import type { StructuredBlock } from "../../_lib/streaming/deepspace-stream";
import type {
  GalleryAssetRef,
  GalleryAssetRetention,
} from "../../../query/_components/blocks/GalleryBlock";
import {} from "../../_lib/streaming/live-token-metrics";

import DeepSpaceComposer, { type DeepSpaceRuntimePhase } from "../composer/DeepSpaceComposer";
import type { DeepSpaceAgentNotePreview } from "../workspace/DeepSpaceEditor";
import DeepSpaceThread from "../DeepSpaceThread";
import DeepSpaceApprovalCard from "../cards/DeepSpaceApprovalCard";
import DeepSpaceQuestionCard, {
  type MCPConnectionPromptOption,
} from "../cards/DeepSpaceQuestionCard";
import DeepSpaceAgentTree from "../workspace/DeepSpaceAgentTree";
import DeepSpaceSidePanel, { type DeepSpaceSidePanelTab } from "../panels/DeepSpaceSidePanel";
import {} from "../../_lib/workspace/workspace-panel-api";
import { normalizeWorkspaceFilePath } from "../../_lib/workspace/workspace-wrap-files";
import {} from "../../_lib/api/agent-mode-api";
import type { AgentMode } from "../../_lib/api/agent-mode-api";
import {} from "../../_lib/workspace/workspace-api";
import type { Workspace } from "../../_lib/workspace/workspace-api";
import DeepSpaceScrollTracker from "../workspace/DeepSpaceScrollTracker";
import {} from "../workspace/DeepSpaceOperationalSummary";
import DeepSpaceGoalBar from "../workspace/DeepSpaceGoalBar";
import { forkConversation } from "../../_lib/api/conversation-api";
import DeepSpaceRevertModal from "../cards/DeepSpaceRevertModal";
import DeepSpaceHandoffModal from "../cards/DeepSpaceHandoffModal";
import {
  formatReviewCommentsPrompt,
  type LineReviewComment,
} from "../../_lib/modules/review-comments";
import {} from "../../_lib/api/recovery-api";

// Deep links name a conversation with this query parameter. The DeepSpace
// page reads the same name when it opens a conversation from a link.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function useChatVisualAndGallery(deps: Record<string, any>) {
  const {
    activeConversationId,
    completionPulseTimeoutRef,
    dispatch,
    linkCopyTimerRef,
    manualCopyFieldRef,
    messagesRef,
    modelFromProvider,
    modelSelectionVersionRef,
    noteArgumentBuffersRef,
    noteCommitCallbackRef,
    notePreviewCallbackRef,
    queueReconnectRef,
    resumedRunRef,
    setAvailableModels,
    setSelectedModelOverride,
    setSelectedProviderOverride,
    state,
    user,
    onVisualBlockChange,
    onAgentNotePreview,
    onAgentNoteCommitted,
  } = deps;
  const handleVisualBlockChange = useCallback(
    async (messageId: string, block: StructuredBlock) => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId) return;
      const expectedRevision =
        typeof (block as StructuredBlock & { revision?: number }).revision === "number"
          ? Math.max(0, Number((block as StructuredBlock & { revision?: number }).revision) - 1)
          : undefined;
      const response = (await fetchWithAuth(
        `/deepspace/chats/${conversationId}/messages/${messageId}/visual-block`,
        {
          method: "PATCH",
          body: JSON.stringify({
            block_id: block.id,
            block,
            ...(expectedRevision === undefined ? {} : { expected_revision: expectedRevision }),
          }),
        },
      )) as Response;
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        toast.error(String(payload?.detail?.message ?? "Visual edit could not be saved."));
        return false;
      }
      const savedMessage = (await response.json()) as {
        content?: string;
        metadata_json?: {
          visual_blocks?: Record<string, { block?: StructuredBlock }>;
        };
      };
      const persistedBlock = savedMessage.metadata_json?.visual_blocks?.[block.id]?.block ?? block;
      const current = messagesRef.current.find(
        (message: DeepSpaceMessage) => message.id === messageId,
      );
      const nextBlocks = (current?.blocks ?? []).map((item: StructuredBlock) =>
        item.id === block.id ? persistedBlock : item,
      );
      dispatch({
        type: "update_message",
        messageId,
        data: {
          blocks: nextBlocks,
          ...(typeof savedMessage.content === "string"
            ? { content: savedMessage.content, rawContent: savedMessage.content }
            : {}),
        },
      });
      try {
        await onVisualBlockChange?.(messageId, persistedBlock);
      } catch (error) {
        toast.error(
          error instanceof Error
            ? error.message
            : "The visual edit could not be saved to the note.",
        );
      }
      return true;
    },
    [activeConversationId, onVisualBlockChange, state.currentConversationId],
  );

  const handleImportGalleryAsset = useCallback(
    async (
      _messageId: string,
      url: string,
      retention: GalleryAssetRetention,
    ): Promise<GalleryAssetRef> => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId)
        throw new Error("Open a DeepSpace conversation before importing images.");
      const response = (await fetchWithAuth(`/deepspace/library/${conversationId}/assets/import`, {
        method: "POST",
        body: JSON.stringify({ url, retention }),
        timeoutMs: 30_000,
      })) as Response;
      const result = (await response.json().catch(() => null)) as {
        id?: string;
        content_type?: string;
        source?: string;
        download_url?: string | null;
        detail?: { message?: string };
      } | null;
      if (!response.ok || !result?.id || !result.download_url) {
        throw new Error(result?.detail?.message ?? "The image could not be cached in this chat.");
      }
      return {
        url,
        owned_url: result.download_url,
        mime_type: result.content_type ?? null,
        status: "owned",
        file_id: result.id,
        retention: result.source === "temporary_asset" ? "temporary" : "library",
      };
    },
    [activeConversationId, state.currentConversationId],
  );

  const handleRetainGalleryAsset = useCallback(
    async (_messageId: string, fileId: string): Promise<GalleryAssetRef> => {
      const conversationId = activeConversationId ?? state.currentConversationId;
      if (!conversationId) throw new Error("Open a DeepSpace conversation before saving images.");
      const response = (await fetchWithAuth(
        `/deepspace/library/${conversationId}/assets/${encodeURIComponent(fileId)}/retain`,
        { method: "POST", body: JSON.stringify({}) },
      )) as Response;
      const result = (await response.json().catch(() => null)) as {
        id?: string;
        content_type?: string;
        download_url?: string | null;
        detail?: { message?: string };
      } | null;
      if (!response.ok || !result?.id || !result.download_url) {
        throw new Error(result?.detail?.message ?? "The image could not be saved to Library.");
      }
      return {
        url: "",
        owned_url: result.download_url,
        mime_type: result.content_type ?? null,
        status: "owned",
        file_id: result.id,
        retention: "library",
      };
    },
    [activeConversationId, state.currentConversationId],
  );

  useEffect(() => {
    noteArgumentBuffersRef.current.clear();
    resumedRunRef.current = null;
    queueReconnectRef.current = null;
  }, [activeConversationId]);

  useEffect(() => {
    notePreviewCallbackRef.current = onAgentNotePreview;
    noteCommitCallbackRef.current = onAgentNoteCommitted;
  }, [onAgentNoteCommitted, onAgentNotePreview]);

  useEffect(() => {
    return () => {
      if (completionPulseTimeoutRef.current !== null) {
        window.clearTimeout(completionPulseTimeoutRef.current);
        completionPulseTimeoutRef.current = null;
      }
      if (linkCopyTimerRef.current !== null) {
        window.clearTimeout(linkCopyTimerRef.current);
        linkCopyTimerRef.current = null;
      }
      manualCopyFieldRef.current?.remove();
      manualCopyFieldRef.current = null;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const fetchModelsAndAssignments = async () => {
      try {
        const [providersResult, assignmentsList] = await Promise.all([
          listProviders().then(
            (providersList) => ({ providersList, providerError: null as unknown }),
            (providerError: unknown) => ({
              providersList: [] as ProviderConfig[],
              providerError,
            }),
          ),
          listAssignments().catch(() => []),
        ]);
        if (!active) return;
        const { providersList, providerError } = providersResult;
        if (providerError) {
          console.error("Failed to load providers for the model picker", providerError);
        }

        const chatAssignment = assignmentsList.find(
          (assignment) => assignment.feature_scope === "chat" && assignment.enabled,
        );
        const chatProviders = providersList.filter((p) => p.enabled && p.supports_chat);
        const allChatModels: Array<{
          providerId: string;
          providerName: string;
          providerType: string;
          supportsModelListing?: boolean;
          modelName: string;
          displayName: string;
          contextWindow?: number | null;
          contextWindowSource?: string | null;
          lastSeenAt?: string | null;
          supportedReasoningEfforts?: string[];
          reasoningCapabilitiesKnown?: boolean;
          reasoningToggleOnly?: boolean;
          reasoningAlwaysOn?: boolean;
        }> = [];

        await Promise.all(
          chatProviders.map(async (provider) => {
            try {
              const models = await listProviderModels(provider.id);
              const chatOnly = models.filter(
                (m) => m.model_kind === "chat" && m.is_available !== false,
              );
              if (active) {
                allChatModels.push(
                  ...chatOnly.map((m) =>
                    modelFromProvider(
                      provider.id,
                      m,
                      provider.display_name,
                      provider.provider_type,
                      provider.supports_model_listing,
                    ),
                  ),
                );
              }
            } catch (err) {
              console.error(`Failed to list models for provider ${provider.id}`, err);
            }
          }),
        );

        if (active) {
          const fallbackModels = chatProviders.flatMap((provider) => {
            const modelName = provider.default_chat_model?.trim();
            return modelName
              ? [
                  {
                    providerId: provider.id,
                    providerName: provider.display_name,
                    providerType: provider.provider_type,
                    supportsModelListing: provider.supports_model_listing,
                    modelName,
                    displayName: modelName,
                    contextWindow: null,
                    contextWindowSource: "provider_default",
                    lastSeenAt: null,
                    ...customProviderReasoningOptions(provider),
                  },
                ]
              : [];
          });
          if (chatAssignment?.model_name && chatAssignment.provider_config_id) {
            const assignedProvider = chatProviders.find(
              (provider) => provider.id === chatAssignment.provider_config_id,
            );
            fallbackModels.push({
              providerId: chatAssignment.provider_config_id,
              providerName: assignedProvider?.display_name ?? chatAssignment.provider_config_id,
              providerType: assignedProvider?.provider_type ?? "unknown",
              supportsModelListing: assignedProvider?.supports_model_listing ?? false,
              modelName: chatAssignment.model_name,
              displayName: chatAssignment.model_name,
              contextWindow: null,
              contextWindowSource: "assignment",
              lastSeenAt: null,
              ...customProviderReasoningOptions(assignedProvider),
            });
          }
          // Keep authoritative model discovery metadata (especially the
          // context window) when a provider default describes the same model.
          // The previous spread order let a null-metadata fallback overwrite
          // the discovered row and forced the composer to guess its limit.
          const merged = new Map<string, (typeof allChatModels)[number]>(
            fallbackModels.map((model: ComposerModelOption) => [
              `${model.providerId}:${model.modelName}`,
              model,
            ]),
          );
          for (const model of allChatModels) {
            merged.set(`${model.providerId}:${model.modelName}`, model);
          }
          setAvailableModels([...merged.values()]);

          // A provider-level default is a real chat selection even when the
          // operator has not created a separate feature assignment. Previously
          // it appeared in the picker but was never selected, leaving a new
          // conversation without a model name or context-window denominator
          // until the user selected that same model again. Do not overwrite a
          // manual selection that happened while this async load was in flight.
          const preferredModel =
            chatAssignment?.model_name && chatAssignment.provider_config_id
              ? {
                  providerId: chatAssignment.provider_config_id,
                  modelName: chatAssignment.model_name,
                }
              : fallbackModels[0]
                ? {
                    providerId: fallbackModels[0].providerId,
                    modelName: fallbackModels[0].modelName,
                  }
                : null;
          if (preferredModel && modelSelectionVersionRef.current === 0) {
            setSelectedModelOverride(
              (current: string | null) => current ?? preferredModel.modelName,
            );
            setSelectedProviderOverride(
              (current: string | null) => current ?? preferredModel.providerId,
            );
          }

          // Render cached models immediately, then refresh incomplete metadata
          // for the active model in the background. This keeps slow provider
          // catalogs from delaying the composer or the rest of the model list.
          const preferredProvider = preferredModel
            ? chatProviders.find((provider) => provider.id === preferredModel.providerId)
            : undefined;
          const cachedPreferredModel = preferredModel
            ? allChatModels.find(
                (model: ComposerModelOption) =>
                  model.providerId === preferredModel.providerId &&
                  model.modelName === preferredModel.modelName,
              )
            : undefined;
          if (
            preferredProvider?.supports_model_listing &&
            shouldRefreshModelMetadata(cachedPreferredModel)
          ) {
            void refreshProviderModels(preferredProvider.id)
              .then((refreshedModels) => {
                if (!active) return;
                const refreshedChatModels = refreshedModels
                  .filter(
                    (model: { model_kind?: string; is_available?: boolean; model_name: string }) =>
                      model.model_kind === "chat" && model.is_available !== false,
                  )
                  .map((model: { model_name: string; context_limit?: number | null }) =>
                    modelFromProvider(
                      preferredProvider.id,
                      model,
                      preferredProvider.display_name,
                      preferredProvider.provider_type,
                      preferredProvider.supports_model_listing,
                    ),
                  );
                if (!refreshedChatModels.length) return;
                setAvailableModels((current: ComposerModelOption[]) => {
                  const merged = new Map(
                    current.map((model: ComposerModelOption) => [
                      `${model.providerId}:${model.modelName}`,
                      model,
                    ]),
                  );
                  for (const model of refreshedChatModels) {
                    merged.set(`${model.providerId}:${model.modelName}`, model);
                  }
                  return [...merged.values()];
                });
              })
              .catch((refreshError) => {
                console.warn("Failed to refresh active model metadata", refreshError);
              });
          }
        }
      } catch (err) {
        console.error("Failed to load models", err);
      }
    };

    void fetchModelsAndAssignments();
    return () => {
      active = false;
    };
  }, [modelFromProvider]);

  return {
    handleVisualBlockChange,
    handleImportGalleryAsset,
    handleRetainGalleryAsset,
  };
}
