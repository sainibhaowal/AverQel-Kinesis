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

export function renderComposerPortals(ctx: ReturnType<typeof useComposerController>) {
  const {
    activeAttachmentTooltip,
    anyComposerPopoverOpen,
    attachLibraryFile,
    attachmentPreview,
    composerSelectionStart,
    conversationId,
    fileMentionsOpen,
    handleFileMentionSelect,
    libraryFiles,
    libraryPickerOpen,
    onPlanModeChange,
    onQueryChange,
    planModeActive,
    query,
    setAttachmentPreview,
    setDismissedSlashPrefix,
    setFileMentionsOpen,
    setLibraryPickerOpen,
    setSlashMenuOpen,
    slashMenuOpen,
    textareaRef,
  } = ctx;
  return (
    <>
      {activeAttachmentTooltip && !anyComposerPopoverOpen
        ? createPortal(
            <span
              id={activeAttachmentTooltip.id}
              role="tooltip"
              className={attachmentTooltipClassName}
              style={{ left: activeAttachmentTooltip.left, top: activeAttachmentTooltip.top }}
            >
              {activeAttachmentTooltip.label}
            </span>,
            document.body,
          )
        : null}
      {attachmentPreview && typeof document !== "undefined"
        ? createPortal(
            <div
              className="fixed inset-0 z-[200] flex items-center justify-center overflow-auto bg-slate-950/45 p-4 backdrop-blur-md"
              role="dialog"
              aria-modal="true"
              aria-label={`Preview ${attachmentPreview.name}`}
              onClick={() => setAttachmentPreview(null)}
            >
              <div
                className="w-full max-w-2xl rounded-2xl border border-emerald-300/40 bg-white p-4 shadow-2xl dark:bg-slate-950"
                onClick={(event) => event.stopPropagation()}
              >
                <div className="mb-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{attachmentPreview.name}</p>
                    <p className="text-xs text-emerald-700">
                      Shared from this composer ·{" "}
                      {attachmentPreview.status === "ready"
                        ? "saved to Library"
                        : attachmentPreview.status}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setAttachmentPreview(null)}
                    aria-label="Close preview"
                  >
                    <X size={18} />
                  </button>
                </div>
                {attachmentPreview.previewUrl ? (
                  <img
                    src={attachmentPreview.previewUrl}
                    alt={attachmentPreview.name}
                    className="max-h-[65vh] w-full rounded-xl object-contain"
                  />
                ) : (
                  <div className="flex h-48 flex-col items-center justify-center rounded-xl bg-emerald-50 text-emerald-900">
                    <FileText size={34} />
                    <span className="mt-2 text-sm">Secure Library file preview</span>
                    <button
                      type="button"
                      onClick={() => {
                        window.dispatchEvent(
                          new CustomEvent("deepspace-library-open", {
                            detail: { fileId: attachmentPreview.id },
                          }),
                        );
                        setAttachmentPreview(null);
                      }}
                      className="mt-3 rounded-lg border border-emerald-500/40 px-3 py-1 text-xs font-semibold"
                    >
                      Open in Library
                    </button>
                  </div>
                )}
              </div>
            </div>,
            document.body,
          )
        : null}
      {libraryPickerOpen && typeof document !== "undefined"
        ? createPortal(
            <div
              className="fixed inset-0 z-[210] flex items-center justify-center overflow-auto bg-slate-950/45 p-4 backdrop-blur-md"
              onClick={() => setLibraryPickerOpen(false)}
            >
              <div
                className="w-full max-w-lg rounded-2xl bg-white p-4 shadow-2xl dark:bg-slate-950"
                onClick={(event) => event.stopPropagation()}
              >
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="font-semibold">Attach from Library</h2>
                  <button
                    type="button"
                    onClick={() => setLibraryPickerOpen(false)}
                    aria-label="Close library picker"
                  >
                    <X size={18} />
                  </button>
                </div>
                <div className="max-h-80 space-y-1 overflow-auto">
                  {libraryFiles.length ? (
                    libraryFiles.map((file) => (
                      <button
                        key={file.id}
                        type="button"
                        onClick={() => attachLibraryFile(file)}
                        className="flex w-full items-center gap-2 rounded-lg p-2 text-left text-sm hover:bg-emerald-50 dark:hover:bg-emerald-950/30"
                      >
                        <FileText size={16} className="text-emerald-600" />
                        <span className="truncate">{file.name}</span>
                      </button>
                    ))
                  ) : (
                    <p className="text-muted-foreground p-3 text-sm">
                      No files in this Library folder yet.
                    </p>
                  )}
                </div>
              </div>
            </div>,
            document.body,
          )
        : null}
      <DeepSpaceFileMentions
        isOpen={fileMentionsOpen}
        onClose={() => setFileMentionsOpen(false)}
        onSelect={handleFileMentionSelect}
        conversationId={conversationId}
        inputValue={query}
        cursorPosition={composerSelectionStart ?? query.length}
        textareaRef={textareaRef}
      />
      <DeepSpaceSlashMenu
        isOpen={slashMenuOpen}
        onClose={() => {
          setDismissedSlashPrefix(query.slice(0, composerSelectionStart ?? query.length));
          setSlashMenuOpen(false);
        }}
        onExecute={async (command) => {
          setSlashMenuOpen(false);
          if (command === "btw") {
            onQueryChange("");
            window.dispatchEvent(
              new CustomEvent("deepspace:btw-open", { detail: { question: "" } }),
            );
            return;
          }
          if (command === "plan") {
            onQueryChange("");
            onPlanModeChange?.(!planModeActive);
            return;
          }
          if (
            conversationId &&
            (command === "compact" || command === "help" || command === "export")
          ) {
            onQueryChange("");
            if (command === "export") {
              const res = await fetchWithAuth(
                `/deepspace/export/${encodeURIComponent(conversationId)}?format=zip`,
              );
              if (res.ok) {
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement("a");
                a.href = url;
                a.download = `deepspace-session-${conversationId.slice(0, 8)}.zip`;
                a.click();
                URL.revokeObjectURL(url);
              }
              return;
            }
            await fetchWithAuth(`/host/chats/${encodeURIComponent(conversationId)}/slash-command`, {
              method: "POST",
              body: JSON.stringify({ input: `/${command}` }),
            });
            return;
          }
          onQueryChange(`/${command} `);
          textareaRef.current?.focus();
        }}
        conversationId={conversationId}
        inputValue={query}
        cursorPosition={composerSelectionStart ?? query.length}
        textareaRef={textareaRef}
      />
    </>
  );
}
