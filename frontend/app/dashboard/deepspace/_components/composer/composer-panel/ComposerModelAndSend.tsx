"use client";

import { AverQelLoader } from "@/app/components/ui/feedback/AverQelLoading";

/* Local object URLs are short-lived, private composer previews; Next image optimization cannot fetch them. */
/* eslint-disable @next/next/no-img-element */

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  Bot,
  ChevronDown,
  Check,
  CircleHelp,
  ClipboardList,
  Gauge,
  GitBranch,
  Mic,
  ShieldCheck,
  Square,
  Trash2,
  ClipboardPaste,
  Paperclip,
  X,
  File as FileIcon,
  FileArchive,
  FileAudio,
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileVideo,
  RotateCw,
  FolderOpen,
  Pencil,
  ArrowDown,
  ArrowUp,
  PanelRight,
  Play,
  Plus,
  Target,
  Sparkles,
  Download,
  MessageSquare,
} from "lucide-react";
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
import {
  getVoiceStatus,
  setupSherpaVoice,
  transcribeVoiceAudio,
  voiceStreamWebSocketUrl,
} from "../../../_lib/api/voice-api";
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
  attachmentExtractionLabel,
  formatAttachmentBytes,
  renderAttachmentFileIcon,
  AttachmentTooltipKind,
  ActiveAttachmentTooltip,
  DeepSpaceRuntimePhase,
  attachmentTooltipClassName,
  getAttachmentTooltipPosition,
  SendIcon,
  resizeComposerTextarea,
  StopIcon,
} from "./composer-shared";
import type { useComposerController } from "./useComposerController";

export function renderComposerModelAndSend(ctx: ReturnType<typeof useComposerController>) {
  const {
    attachments,
    availableModels,
    dropdownRef,
    editingQueuedTurnId,
    effortColor,
    expandedProviderId,
    formatReasoningEffort,
    isRecordingVoice,
    isStreaming,
    isTranscribingVoice,
    modelDropdownOpen,
    modelName,
    modelSearch,
    modelSelectionMode,
    normalizedModelSearch,
    onModelSelect,
    onModelSelectionModeChange,
    onReasoningEffortChange,
    onResumeCheckpoint,
    onSteer,
    onStop,
    pillClass,
    providerGroups,
    query,
    queueAction,
    queueSplitMenuOpen,
    queueSplitMenuRef,
    reasoningDropdownOpen,
    reasoningDropdownRef,
    reasoningEffort,
    reasoningOptions,
    resumableCheckpoint,
    reviewComments,
    runtimeLegendOpen,
    runtimeLegendRef,
    selectedModelMetadata,
    selectedProviderId,
    setModelDropdownOpen,
    setModelGroupExpansion,
    setModelSearch,
    setQueueSplitMenuOpen,
    setReasoningDropdownOpen,
    setRuntimeLegendOpen,
    shouldShowActiveResponseControls,
    stopping,
    submitWithAttachments,
    toggleVoiceDictation,
  } = ctx;
  return (
    <>
      {/* Functional Model Dropdown */}
      <div ref={dropdownRef} className="relative flex-shrink-0">
        <button
          type="button"
          onClick={() => {
            setModelDropdownOpen((open) => {
              if (open) setModelSearch("");
              return !open;
            });
          }}
          disabled={isStreaming}
          className={`${pillClass} border-glass-border bg-surface-2 text-foreground/60 hover:text-foreground flex items-center gap-1.5 transition-all hover:bg-white/5 active:scale-95`}
        >
          {isStreaming ? (
            <motion.span
              aria-hidden="true"
              className="inline-flex text-cyan-300"
              animate={{
                rotate: [0, -8, 8, -4, 0],
                scale: [1, 1.12, 1],
                filter: [
                  "drop-shadow(0 0 0 rgba(103,232,249,0))",
                  "drop-shadow(0 0 5px rgba(103,232,249,.9))",
                  "drop-shadow(0 0 0 rgba(103,232,249,0))",
                ],
              }}
              transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
            >
              <Bot size={11} />
            </motion.span>
          ) : (
            <Bot size={11} />
          )}
          <span className="max-w-[11rem] truncate">{modelName || "Select Model"}</span>
          <ChevronDown
            size={11}
            className={`transition-transform duration-200 ${modelDropdownOpen ? "rotate-180" : ""}`}
          />
        </button>

        <AnimatePresence>
          {modelDropdownOpen && (
            <motion.div
              initial={{ opacity: 0, y: 8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 6, scale: 0.98 }}
              transition={{ duration: 0.16, ease: "easeOut" }}
              className="deepspace-model-menu absolute bottom-full left-0 z-[100] mb-2 flex h-[min(22rem,calc(100dvh-2rem))] w-[min(31rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-xl border p-1"
            >
              {onModelSelectionModeChange ? (
                <div className="deepspace-model-menu-auto border-b border-white/8 p-1">
                  <button
                    type="button"
                    role="switch"
                    aria-checked={modelSelectionMode === "auto"}
                    aria-label="Let DeepSpace choose the model"
                    onClick={() =>
                      onModelSelectionModeChange(modelSelectionMode === "auto" ? "manual" : "auto")
                    }
                    className="flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-left text-xs transition-all hover:bg-white/[0.06]"
                  >
                    <span className="flex min-w-0 flex-col">
                      <span className="font-medium text-white/90">Let DeepSpace choose</span>
                      <span className="text-[10px] text-white/50">
                        {modelSelectionMode === "auto"
                          ? "The model is picked for each turn."
                          : "This conversation uses the model you pick."}
                      </span>
                    </span>
                    <span
                      aria-hidden="true"
                      className={`relative h-4 w-7 shrink-0 rounded-full transition-colors ${
                        modelSelectionMode === "auto" ? "bg-emerald-400/70" : "bg-white/15"
                      }`}
                    >
                      <span
                        className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition-transform ${
                          modelSelectionMode === "auto" ? "translate-x-3.5" : "translate-x-0.5"
                        }`}
                      />
                    </span>
                  </button>
                </div>
              ) : null}
              <div className="deepspace-model-menu-search-shell sticky top-0 z-10 p-1">
                <input
                  type="search"
                  value={modelSearch}
                  onChange={(event) => setModelSearch(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      setModelSearch("");
                      setModelDropdownOpen(false);
                    }
                  }}
                  autoFocus
                  placeholder="Search models..."
                  aria-label="Search models"
                  className="deepspace-model-menu-search h-8 w-full rounded-md border px-2.5 text-xs outline-none"
                />
              </div>
              {providerGroups.length > 0 ? (
                <div className="deepspace-model-menu-list min-h-0 flex-1 overflow-y-auto p-1">
                  {providerGroups.map((group) => {
                    const expanded = expandedProviderId === group.providerId;
                    const groupId = `deepspace-model-group-${group.providerId}`;
                    return (
                      <section key={group.providerId} className="deepspace-model-provider-group">
                        <button
                          type="button"
                          aria-expanded={expanded}
                          aria-controls={groupId}
                          onClick={() =>
                            setModelGroupExpansion({
                              search: normalizedModelSearch,
                              providerId: expanded ? null : group.providerId,
                            })
                          }
                          className="deepspace-model-provider-heading flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left transition-colors"
                        >
                          <span
                            aria-hidden="true"
                            className="deepspace-model-provider-mark flex h-7 w-7 shrink-0 items-center justify-center"
                          >
                            <ProviderLogo providerType={group.providerType} size={22} />
                          </span>
                          <span className="flex min-w-0 flex-1 flex-col">
                            <span
                              role="heading"
                              aria-level={3}
                              className="deepspace-model-provider-name truncate text-xs font-semibold"
                            >
                              {group.providerName}
                            </span>
                            {group.providerType && (
                              <span className="deepspace-model-provider-type truncate text-[9px] tracking-wide uppercase">
                                {group.providerType.replaceAll("_", " ")}
                              </span>
                            )}
                          </span>
                          <span className="deepspace-model-provider-count shrink-0 text-[10px] tabular-nums">
                            {group.models.length}
                          </span>
                          <ChevronDown
                            size={12}
                            aria-hidden="true"
                            className={`deepspace-model-provider-chevron shrink-0 transition-transform duration-150 ${expanded ? "rotate-180" : ""}`}
                          />
                        </button>
                        {expanded && (
                          <div
                            id={groupId}
                            role="group"
                            aria-label={`${group.providerName} models`}
                            className="deepspace-model-provider-models space-y-0.5 pb-1 pl-2"
                          >
                            {group.models.map((m) => {
                              const selected =
                                m.modelName === modelName &&
                                (!selectedProviderId || m.providerId === selectedProviderId);
                              return (
                                <button
                                  key={`${m.providerId}-${m.modelName}`}
                                  type="button"
                                  onClick={() => {
                                    onModelSelect?.(m.providerId, m.modelName);
                                    setModelDropdownOpen(false);
                                    setModelSearch("");
                                  }}
                                  className={`deepspace-model-menu-option flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-all ${
                                    selected
                                      ? "deepspace-model-menu-option--selected font-medium"
                                      : ""
                                  }`}
                                >
                                  <span className="flex min-w-0 items-center gap-1.5 truncate">
                                    <span className="deepspace-model-menu-name truncate">
                                      {m.displayName}
                                    </span>
                                    {m.quantization && (
                                      <span className="deepspace-model-menu-quantization shrink-0 text-[9px] font-semibold tracking-wide uppercase">
                                        {m.quantization}
                                      </span>
                                    )}
                                  </span>
                                  {selected && (
                                    <Check
                                      size={11}
                                      className="deepspace-model-menu-check ml-2 flex-shrink-0"
                                    />
                                  )}
                                </button>
                              );
                            })}
                          </div>
                        )}
                      </section>
                    );
                  })}
                </div>
              ) : (
                <div className="deepspace-model-menu-empty px-2.5 py-3 text-xs italic">
                  {availableModels.length ? "No matching models" : "No models found"}
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      <div ref={reasoningDropdownRef} className="relative flex-shrink-0">
        {(() => {
          const effortLabel =
            reasoningEffort === "off"
              ? "Off"
              : !reasoningEffort
                ? selectedModelMetadata?.reasoningAlwaysOn
                  ? "On · Default"
                  : selectedModelMetadata?.reasoningCapabilitiesKnown
                    ? "Provider default"
                    : "Auto"
                : selectedModelMetadata?.reasoningToggleOnly && reasoningEffort === "on"
                  ? "On"
                  : formatReasoningEffort(reasoningEffort);
          const activeBars =
            reasoningEffort === "off"
              ? 0
              : reasoningEffort === "low" || reasoningEffort === "minimal"
                ? 1
                : reasoningEffort === "medium"
                  ? 2
                  : reasoningEffort === "high" ||
                      reasoningEffort === "xhigh" ||
                      reasoningEffort === "very_high" ||
                      reasoningEffort === "max" ||
                      reasoningEffort === "on"
                    ? 3
                    : 2;
          return (
            <button
              type="button"
              disabled={isStreaming}
              onClick={() => setReasoningDropdownOpen((open) => !open)}
              aria-label={`Reasoning effort: ${effortLabel}`}
              title={`Reasoning effort: ${effortLabel}`}
              aria-expanded={reasoningDropdownOpen}
              className={`${pillClass} bg-surface-2 text-foreground/75 hover:text-foreground flex items-center gap-1.5 border-white/10 px-2 transition-all hover:border-cyan-300/40`}
            >
              <Gauge size={13} className="shrink-0" />
              <span className="flex items-end gap-[1.5px]" aria-hidden="true">
                {[1, 2, 3].map((bar) => (
                  <span
                    key={bar}
                    className={`w-[2px] rounded-full transition-colors ${
                      bar <= activeBars ? effortColor(reasoningEffort ?? null) : "bg-foreground/20"
                    }`}
                    style={{ height: `${4 + bar * 2.5}px` }}
                  />
                ))}
              </span>
              <ChevronDown size={10} className={reasoningDropdownOpen ? "rotate-180" : ""} />
            </button>
          );
        })()}
        <AnimatePresence>
          {reasoningDropdownOpen && (
            <motion.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 4 }}
              className="deepspace-reasoning-menu border-glass-border text-foreground absolute bottom-full left-0 isolate z-[70] mb-2 min-w-[150px] rounded-xl border bg-[#f4fbf7] p-1 shadow-[0_16px_40px_rgba(0,0,0,0.45)] dark:bg-[#101612]"
            >
              {reasoningOptions.map((effort) => (
                <button
                  key={effort === null ? "auto" : effort}
                  type="button"
                  onClick={() => {
                    onReasoningEffortChange?.(effort);
                    setReasoningDropdownOpen(false);
                  }}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs ${reasoningEffort === effort ? "bg-cyan-400/15 text-cyan-200" : "text-foreground/75 hover:bg-foreground/[0.05]"}`}
                >
                  <span className={`h-2 w-2 rounded-full ${effortColor(effort)}`} />
                  {!effort
                    ? selectedModelMetadata?.reasoningAlwaysOn
                      ? "Provider default (always on)"
                      : "Provider default"
                    : effort === "off"
                      ? "Off"
                      : selectedModelMetadata?.reasoningToggleOnly && effort === "on"
                        ? "On"
                        : formatReasoningEffort(effort)}
                </button>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </>
  );
}
