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

export function renderComposerSendControls(ctx: ReturnType<typeof useComposerController>) {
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
      <div ref={runtimeLegendRef} className="relative flex-shrink-0">
        <button
          type="button"
          onClick={() => setRuntimeLegendOpen((open) => !open)}
          aria-label="Show DeepSpace status legend"
          aria-expanded={runtimeLegendOpen}
          title="DeepSpace status legend"
          className={`deepspace-composer-control flex h-8 w-8 items-center justify-center rounded-lg border transition-all duration-200 ${
            runtimeLegendOpen
              ? "border-cyan-600/40 bg-cyan-100 text-cyan-800 dark:border-cyan-400/45 dark:bg-cyan-400/15 dark:text-cyan-200"
              : "border-slate-300 bg-white/80 text-slate-500 hover:border-cyan-500/40 hover:text-cyan-700 dark:border-white/10 dark:bg-black/30 dark:text-white/45 dark:hover:border-cyan-400/30 dark:hover:text-cyan-200"
          }`}
        >
          <CircleHelp size={14} />
        </button>
        <AnimatePresence>
          {runtimeLegendOpen && (
            <motion.div
              initial={{ opacity: 0, y: 6, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 4, scale: 0.98 }}
              transition={{ duration: 0.14, ease: "easeOut" }}
              role="dialog"
              aria-label="DeepSpace status legend"
              className="absolute right-0 bottom-full isolate z-[70] mb-2 w-[min(19rem,calc(100vw-2rem))] rounded-xl border border-slate-200 bg-white/95 p-3 text-[10px] leading-4 text-slate-600 shadow-2xl ring-1 ring-slate-900/10 backdrop-blur-xl dark:border-white/10 dark:bg-[#0b1411]/95 dark:text-white/65 dark:ring-black/50"
            >
              <div className="mb-2 flex items-center justify-between gap-3 text-[11px] font-semibold tracking-wide text-slate-900 dark:text-white/90">
                <span>DeepSpace status</span>
                <button
                  type="button"
                  onClick={() => setRuntimeLegendOpen(false)}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-slate-300/80 bg-slate-100 text-slate-700 transition-colors hover:bg-slate-200 hover:text-slate-950 dark:border-white/15 dark:bg-white/10 dark:text-white/80 dark:hover:bg-white/20 dark:hover:text-white"
                  aria-label="Close status legend"
                  title="Close"
                >
                  <X size={13} />
                </button>
              </div>
              <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                {[
                  ["bg-emerald-400", "Ready / typing"],
                  ["bg-amber-300", "Submitting"],
                  ["bg-cyan-300", "Thinking / receiving"],
                  ["bg-blue-400", "Web/search tool"],
                  ["bg-violet-300", "Reading data"],
                  ["bg-fuchsia-300", "Writing data"],
                  ["bg-slate-500 dark:bg-white", "Completed"],
                  ["bg-red-400", "Error"],
                ].map(([color, label]) => (
                  <span key={label} className="flex items-center gap-1.5">
                    <span className={`h-1.5 w-1.5 rounded-full ${color}`} aria-hidden="true" />
                    {label}
                  </span>
                ))}
              </div>
              <p className="mt-2 border-t border-slate-200 pt-2 text-slate-500 dark:border-white/10 dark:text-white/45">
                The square button stops a running response; the send button sends your message.
                Context glow shifts from cyan to amber/red as the model window fills.
              </p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {(() => {
        const hasContent = Boolean(
          query.trim() ||
          attachments.some((item) => item.status === "ready") ||
          reviewComments.length > 0,
        );
        return (
          <div className="flex flex-shrink-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              onClick={() => void toggleVoiceDictation()}
              disabled={isTranscribingVoice}
              aria-label={isRecordingVoice ? "Stop voice dictation" : "Voice dictation"}
              title={
                isTranscribingVoice
                  ? "Transcribing audio..."
                  : isRecordingVoice
                    ? "Stop recording"
                    : "Dictate prompt"
              }
              className={`deepspace-composer-control relative flex h-10 w-10 items-center justify-center rounded-xl border transition-colors disabled:opacity-50 ${
                isRecordingVoice
                  ? "border-red-500/50 bg-red-500/15 text-red-500"
                  : "border-border-subtle bg-surface-1 text-text-muted hover:text-text-primary hover:bg-surface-2"
              }`}
            >
              {isTranscribingVoice ? (
                <AverQelLoader size={16} className="animate-spin" />
              ) : isRecordingVoice ? (
                <Square size={14} className="fill-current" />
              ) : (
                <Mic size={16} />
              )}
            </button>
            {editingQueuedTurnId ? (
              <motion.button
                type="button"
                onClick={submitWithAttachments}
                disabled={!query.trim() || queueAction !== null}
                aria-label="Save queued prompt"
                title="Save this prompt and keep its queue position"
                className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                whileHover={{ scale: 1.06 }}
                whileTap={{ scale: 0.94 }}
              >
                <Check className="h-[18px] w-[18px]" strokeWidth={2.5} />
              </motion.button>
            ) : isStreaming ? (
              hasContent ? (
                <>
                  {shouldShowActiveResponseControls ? (
                    <motion.button
                      type="button"
                      onClick={onStop}
                      disabled={stopping}
                      aria-label={stopping ? "Stopping response" : "Stop response"}
                      title={
                        stopping ? "Waiting for the server to stop this response" : "Stop response"
                      }
                      className="deepspace-composer-control deepspace-composer-stop flex h-10 w-10 items-center justify-center rounded-xl border border-red-300/45 bg-red-400/10 text-red-100 transition hover:bg-red-400/20 active:scale-95 disabled:cursor-wait disabled:opacity-55"
                      whileTap={{ scale: 0.94 }}
                    >
                      {stopping ? <AverQelLoader size={16} aria-hidden="true" /> : <StopIcon />}
                    </motion.button>
                  ) : null}
                  <div ref={queueSplitMenuRef} className="relative flex items-center">
                    <div className="border-primary/45 from-primary/95 to-primary text-primary-foreground flex h-10 items-stretch overflow-hidden rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)]">
                      <button
                        type="button"
                        onClick={() => {
                          setQueueSplitMenuOpen(false);
                          submitWithAttachments();
                        }}
                        disabled={attachments.some(
                          (item) => item.status === "uploading" || item.status === "processing",
                        )}
                        aria-label="Queue message"
                        title="Add to queue (will run after current response finishes)"
                        className="deepspace-composer-control deepspace-composer-send inline-flex cursor-pointer items-center gap-1.5 px-3 text-xs font-semibold transition hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <ArrowUp className="h-3.5 w-3.5" strokeWidth={2.4} />
                        <span>Queue</span>
                      </button>
                      {shouldShowActiveResponseControls ? (
                        <button
                          type="button"
                          onClick={() => setQueueSplitMenuOpen((prev) => !prev)}
                          aria-label="More queue options"
                          aria-haspopup="menu"
                          aria-expanded={queueSplitMenuOpen}
                          title="Steer or queue options"
                          className="deepspace-composer-control deepspace-composer-send flex cursor-pointer items-center justify-center border-l border-white/25 px-2 transition hover:brightness-110 active:brightness-95"
                        >
                          <ChevronDown
                            className={`h-3.5 w-3.5 transition-transform duration-150 ${
                              queueSplitMenuOpen ? "rotate-180" : ""
                            }`}
                          />
                        </button>
                      ) : null}
                    </div>
                    {queueSplitMenuOpen && shouldShowActiveResponseControls ? (
                      <div
                        role="menu"
                        aria-label="Queue send options"
                        className="absolute right-0 bottom-12 z-[120] w-56 rounded-xl border border-teal-700/20 bg-[#f6fbf9] p-1 text-xs shadow-xl dark:border-white/15 dark:bg-[#101612]"
                      >
                        <button
                          type="button"
                          role="menuitem"
                          aria-label="Steer now"
                          onClick={() => {
                            setQueueSplitMenuOpen(false);
                            onSteer?.();
                          }}
                          className="flex w-full cursor-pointer items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-amber-500/12 dark:hover:bg-amber-300/10"
                        >
                          <span className="mt-0.5 font-mono text-xs font-bold text-amber-700 dark:text-amber-300">
                            ↳
                          </span>
                          <span className="min-w-0">
                            <span className="block font-semibold text-slate-900 dark:text-amber-100">
                              Steer now
                            </span>
                            <span className="block text-[11px] text-slate-600 dark:text-slate-400">
                              Stop active turn &amp; run next
                            </span>
                          </span>
                        </button>
                      </div>
                    ) : null}
                  </div>
                </>
              ) : shouldShowActiveResponseControls ? (
                <motion.button
                  type="button"
                  onClick={onStop}
                  disabled={stopping}
                  aria-label={stopping ? "Stopping response" : "Stop response"}
                  title={
                    stopping ? "Waiting for the server to stop this response" : "Stop response"
                  }
                  className="deepspace-composer-control deepspace-composer-stop flex h-10 w-10 items-center justify-center rounded-xl border border-red-300/45 bg-red-400/10 text-red-100 transition hover:bg-red-400/20 active:scale-95 disabled:cursor-wait disabled:opacity-55"
                  whileTap={{ scale: 0.94 }}
                >
                  {stopping ? <AverQelLoader size={16} aria-hidden="true" /> : <StopIcon />}
                </motion.button>
              ) : (
                <motion.button
                  type="button"
                  onClick={submitWithAttachments}
                  disabled={
                    !hasContent ||
                    attachments.some(
                      (item) => item.status === "uploading" || item.status === "processing",
                    )
                  }
                  aria-label="Queue message"
                  title="Add to queue (will run after current response finishes)"
                  className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                  whileHover={{ scale: 1.06 }}
                  whileTap={{ scale: 0.94 }}
                >
                  <SendIcon />
                </motion.button>
              )
            ) : resumableCheckpoint && onResumeCheckpoint && !hasContent ? (
              <motion.button
                type="button"
                onClick={onResumeCheckpoint}
                aria-label="Resume from checkpoint"
                title="Resume interrupted turn from saved checkpoint on this same conversation"
                className="deepspace-composer-control deepspace-composer-send inline-flex h-10 items-center gap-1.5 rounded-xl border border-emerald-400/50 bg-emerald-500 px-3.5 text-xs font-semibold text-white shadow-[0_8px_20px_rgba(16,185,129,0.28)] transition hover:brightness-110 active:brightness-95"
                whileHover={{ scale: 1.04 }}
                whileTap={{ scale: 0.96 }}
              >
                <Play className="h-3.5 w-3.5 fill-current" />
                <span>Resume</span>
              </motion.button>
            ) : (
              <motion.button
                type="button"
                onClick={submitWithAttachments}
                disabled={
                  !hasContent ||
                  attachments.some(
                    (item) => item.status === "uploading" || item.status === "processing",
                  )
                }
                aria-label="Send message"
                title="Send message"
                className="deepspace-composer-control deepspace-composer-send border-primary/45 from-primary/95 to-primary text-primary-foreground hover:border-primary/70 disabled:border-border-subtle disabled:bg-surface-2 disabled:text-muted-foreground relative flex h-10 w-10 items-center justify-center rounded-xl border bg-gradient-to-br shadow-[0_8px_20px_rgba(var(--primary),0.25)] transition-[border-color,background-color,box-shadow,filter] hover:brightness-110 active:brightness-95 disabled:cursor-not-allowed disabled:shadow-none"
                whileHover={{ scale: 1.06 }}
                whileTap={{ scale: 0.94 }}
              >
                <SendIcon />
              </motion.button>
            )}
          </div>
        );
      })()}
    </>
  );
}
