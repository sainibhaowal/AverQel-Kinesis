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

export function renderComposerToolbarLeft(ctx: ReturnType<typeof useComposerController>) {
  const {
    actionsMenuOpen,
    actionsMenuRef,
    activeAttachmentTooltip,
    activeSandboxMode,
    agentMode,
    agentModes,
    agentTreeOpen,
    conversationId,
    creatingWorkspace,
    defaultAgentMode,
    editingQueuedTurnId,
    fileInputRef,
    modelName,
    onAgentModeChange,
    onAgentTreeToggle,
    onCreateWorkspace,
    onDeleteWorkspace,
    onOpenHandoff,
    onPlanModeChange,
    onQueryChange,
    onSandboxModeChange,
    onSidePanelToggle,
    onWorkspaceChange,
    openLibraryPicker,
    pasteFromClipboard,
    planModeActive,
    query,
    runningAction,
    sandboxDropdownOpen,
    sandboxEffectiveMode,
    sandboxMode,
    sandboxModeLimitReason,
    sandboxModeLimited,
    sandboxModeTooltip,
    sandboxRef,
    setActionsMenuOpen,
    setActiveAttachmentTooltip,
    setComposerSelectionStart,
    setLibraryPickerOpen,
    setModelDropdownOpen,
    setRunningAction,
    setSandboxDropdownOpen,
    showAttachmentTooltip,
    sidePanelOpen,
    textareaRef,
    workspace,
    workspaces,
  } = ctx;
  return (
    <>
      <div className="deepspace-attachment-actions flex shrink-0 gap-1.5">
        <div ref={actionsMenuRef} className="relative">
          <button
            type="button"
            onClick={() => setActionsMenuOpen((open) => !open)}
            disabled={editingQueuedTurnId !== null}
            aria-haspopup="menu"
            aria-expanded={actionsMenuOpen}
            aria-label="DeepSpace actions"
            title="DeepSpace actions (Goal, Plan, Skills, Compact, Export, and more)"
            className={`deepspace-attachment-action ${
              actionsMenuOpen ? "deepspace-attachment-action--active" : ""
            }`}
          >
            <Plus size={16} />
          </button>
          {actionsMenuOpen ? (
            <div
              role="menu"
              aria-label="DeepSpace actions"
              className="border-border bg-card text-card-foreground absolute bottom-full left-0 z-[110] mb-2 max-h-[min(26rem,calc(100dvh-2rem))] w-[min(22rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border p-1.5 shadow-xl"
            >
              <div className="text-muted-foreground px-2.5 py-1 text-[10px] font-semibold tracking-wider uppercase">
                Add &amp; Modes
              </div>
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId}
                onClick={() => {
                  setActionsMenuOpen(false);
                  fileInputRef.current?.click();
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Paperclip size={14} /> File
                </span>
                <span className="text-muted-foreground text-[11px]">Attach from device</span>
              </button>
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId}
                onClick={() => {
                  setActionsMenuOpen(false);
                  setLibraryPickerOpen(true);
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <FolderOpen size={14} /> Library
                </span>
                <span className="text-muted-foreground text-[11px]">Attach Library files</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setActionsMenuOpen(false);
                  onQueryChange("/goal ");
                  textareaRef.current?.focus();
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Target size={14} /> Goal
                </span>
                <span className="text-muted-foreground text-[11px]">Set or view goal</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setActionsMenuOpen(false);
                  onPlanModeChange?.(!planModeActive);
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
              >
                <span className="flex items-center gap-2 font-medium">
                  <ClipboardList size={14} /> Plan
                </span>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                    planModeActive ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground"
                  }`}
                >
                  {planModeActive ? "On" : "Off"}
                </span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setActionsMenuOpen(false);
                  const next = query ? `${query.trimEnd()} /` : "/";
                  onQueryChange(next);
                  setComposerSelectionStart(next.length);
                  textareaRef.current?.focus();
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Sparkles size={14} /> Skills
                </span>
                <span className="text-muted-foreground text-[11px]">Insert workspace skill</span>
              </button>
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId || runningAction === "feedback"}
                onClick={() => {
                  setActionsMenuOpen(false);
                  if (!conversationId) return;
                  setRunningAction("feedback");
                  void fetchWithAuth(
                    `/deepspace/chats/${encodeURIComponent(conversationId)}/feedback`,
                    {
                      method: "POST",
                      body: JSON.stringify({ rating: "positive" }),
                    },
                  ).finally(() => setRunningAction(null));
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <MessageSquare size={14} /> Feedback
                </span>
                <span className="text-muted-foreground text-[11px]">Record positive feedback</span>
              </button>

              <div className="border-border text-muted-foreground mt-1 border-t px-2.5 pt-1.5 pb-1 text-[10px] font-semibold tracking-wider uppercase">
                Commands &amp; Panels
              </div>
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId || runningAction === "compact"}
                onClick={() => {
                  setActionsMenuOpen(false);
                  if (!conversationId) return;
                  setRunningAction("compact");
                  void fetchWithAuth(
                    `/host/chats/${encodeURIComponent(conversationId)}/slash-command`,
                    {
                      method: "POST",
                      body: JSON.stringify({ input: "/compact" }),
                    },
                  ).finally(() => setRunningAction(null));
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Gauge size={14} /> Compact
                </span>
                <span className="text-muted-foreground text-[11px]">Compact older history</span>
              </button>
              {onSandboxModeChange ? (
                <button
                  type="button"
                  role="menuitem"
                  disabled={!conversationId}
                  onClick={() => {
                    setActionsMenuOpen(false);
                    setSandboxDropdownOpen(true);
                  }}
                  className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                >
                  <span className="flex items-center gap-2 font-medium">
                    <ShieldCheck size={14} /> Permission
                  </span>
                  <span className="text-muted-foreground text-[11px]">{activeSandboxMode}</span>
                </button>
              ) : null}
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setActionsMenuOpen(false);
                  setModelDropdownOpen(true);
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px]"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Bot size={14} /> Model
                </span>
                <span className="text-muted-foreground max-w-[9rem] truncate text-[11px]">
                  {modelName ?? "Select model"}
                </span>
              </button>
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId}
                onClick={() => {
                  setActionsMenuOpen(false);
                  onAgentTreeToggle?.();
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <GitBranch size={14} /> Agent tree
                </span>
                <span className="text-muted-foreground text-[11px]">
                  {agentTreeOpen ? "Open" : "Closed"}
                </span>
              </button>
              {onSidePanelToggle ? (
                <button
                  type="button"
                  role="menuitem"
                  disabled={!conversationId}
                  onClick={() => {
                    setActionsMenuOpen(false);
                    onSidePanelToggle();
                  }}
                  className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
                >
                  <span className="flex items-center gap-2 font-medium">
                    <PanelRight size={14} /> Workspace panel
                  </span>
                  <span className="text-muted-foreground text-[11px]">
                    {sidePanelOpen ? "Open" : "Closed"}
                  </span>
                </button>
              ) : null}
              <button
                type="button"
                role="menuitem"
                disabled={!conversationId || runningAction === "export"}
                onClick={() => {
                  setActionsMenuOpen(false);
                  if (!conversationId) return;
                  setRunningAction("export");
                  void fetchWithAuth(
                    `/deepspace/export/${encodeURIComponent(conversationId)}?format=zip`,
                  )
                    .then(async (res) => {
                      if (!res.ok) return;
                      const blob = await res.blob();
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = `deepspace-session-${conversationId.slice(0, 8)}.zip`;
                      a.click();
                      URL.revokeObjectURL(url);
                    })
                    .finally(() => setRunningAction(null));
                }}
                className="hover:bg-muted/80 flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[12px] disabled:opacity-45"
              >
                <span className="flex items-center gap-2 font-medium">
                  <Download size={14} /> Export
                </span>
                <span className="text-muted-foreground text-[11px]">Download ZIP log</span>
              </button>
            </div>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => onPlanModeChange?.(!planModeActive)}
          onMouseEnter={(event) =>
            showAttachmentTooltip(
              "plan",
              "deepspace-plan-mode-tooltip",
              planModeActive
                ? "Plan mode is on. DeepSpace designs the work before it acts."
                : "Plan mode. DeepSpace designs the work and you approve the plan first.",
              event.currentTarget,
            )
          }
          onMouseLeave={() => setActiveAttachmentTooltip(null)}
          onFocus={(event) =>
            showAttachmentTooltip(
              "plan",
              "deepspace-plan-mode-tooltip",
              planModeActive
                ? "Plan mode is on. DeepSpace designs the work before it acts."
                : "Plan mode. DeepSpace designs the work and you approve the plan first.",
              event.currentTarget,
            )
          }
          onBlur={() => setActiveAttachmentTooltip(null)}
          disabled={editingQueuedTurnId !== null}
          aria-pressed={planModeActive}
          aria-label={planModeActive ? "Leave plan mode" : "Enter plan mode"}
          aria-describedby={
            activeAttachmentTooltip?.kind === "plan" ? "deepspace-plan-mode-tooltip" : undefined
          }
          className={`deepspace-attachment-action ${
            planModeActive ? "deepspace-attachment-action--active" : ""
          }`}
        >
          <ClipboardList size={16} />
        </button>
        <button
          type="button"
          onClick={() => onAgentTreeToggle?.()}
          onMouseEnter={(event) =>
            showAttachmentTooltip(
              "agent-tree",
              "deepspace-agent-tree-tooltip",
              "Show the child agents of this conversation",
              event.currentTarget,
            )
          }
          onMouseLeave={() => setActiveAttachmentTooltip(null)}
          onFocus={(event) =>
            showAttachmentTooltip(
              "agent-tree",
              "deepspace-agent-tree-tooltip",
              "Show the child agents of this conversation",
              event.currentTarget,
            )
          }
          onBlur={() => setActiveAttachmentTooltip(null)}
          disabled={!conversationId}
          aria-pressed={agentTreeOpen}
          aria-label={agentTreeOpen ? "Hide the agent tree" : "Show the agent tree"}
          aria-describedby={
            activeAttachmentTooltip?.kind === "agent-tree"
              ? "deepspace-agent-tree-tooltip"
              : undefined
          }
          className={`deepspace-attachment-action ${
            agentTreeOpen ? "deepspace-attachment-action--active" : ""
          }`}
        >
          <GitBranch size={16} />
        </button>
        {onSidePanelToggle ? (
          <button
            type="button"
            onClick={() => onSidePanelToggle()}
            disabled={!conversationId}
            aria-pressed={sidePanelOpen}
            aria-label={sidePanelOpen ? "Hide the workspace panel" : "Show the workspace panel"}
            title="Show the workspace files, a terminal, and the in-app browser"
            className={`deepspace-attachment-action ${
              sidePanelOpen ? "deepspace-attachment-action--active" : ""
            }`}
          >
            <PanelRight size={16} />
          </button>
        ) : null}
        {onWorkspaceChange ? (
          <DeepSpaceWorkspaceMenu
            workspaces={workspaces}
            workspace={workspace}
            onWorkspaceChange={onWorkspaceChange}
            onCreateWorkspace={onCreateWorkspace ?? (() => undefined)}
            onDeleteWorkspace={onDeleteWorkspace}
            onOpenHandoff={onOpenHandoff}
            creating={creatingWorkspace}
            disabled={!conversationId || editingQueuedTurnId !== null}
            triggerClassName="deepspace-attachment-action deepspace-workspace-trigger"
            onMouseEnter={(event) =>
              showAttachmentTooltip(
                "workspace",
                "deepspace-workspace-tooltip",
                workspace?.name ? `Workspace: ${workspace.name}` : "Workspace",
                event.currentTarget,
              )
            }
            onMouseLeave={() => setActiveAttachmentTooltip(null)}
            onFocus={(event) =>
              showAttachmentTooltip(
                "workspace",
                "deepspace-workspace-tooltip",
                workspace?.name ? `Workspace: ${workspace.name}` : "Workspace",
                event.currentTarget,
              )
            }
            onBlur={() => setActiveAttachmentTooltip(null)}
            aria-describedby={
              activeAttachmentTooltip?.kind === "workspace"
                ? "deepspace-workspace-tooltip"
                : undefined
            }
          />
        ) : null}
        {onAgentModeChange ? (
          <DeepSpaceAgentModeMenu
            modes={agentModes}
            mode={agentMode ?? ""}
            defaultMode={defaultAgentMode}
            onModeChange={onAgentModeChange}
            disabled={editingQueuedTurnId !== null}
            triggerClassName="deepspace-attachment-action deepspace-agent-mode-trigger"
            onMouseEnter={(event) =>
              showAttachmentTooltip(
                "agent-mode",
                "deepspace-agent-mode-tooltip",
                `Agent mode: ${agentModes.find((m) => m.id === agentMode)?.name ?? agentMode ?? "Default"}`,
                event.currentTarget,
              )
            }
            onMouseLeave={() => setActiveAttachmentTooltip(null)}
            onFocus={(event) =>
              showAttachmentTooltip(
                "agent-mode",
                "deepspace-agent-mode-tooltip",
                `Agent mode: ${agentModes.find((m) => m.id === agentMode)?.name ?? agentMode ?? "Default"}`,
                event.currentTarget,
              )
            }
            onBlur={() => setActiveAttachmentTooltip(null)}
            aria-describedby={
              activeAttachmentTooltip?.kind === "agent-mode"
                ? "deepspace-agent-mode-tooltip"
                : undefined
            }
          />
        ) : null}
        {onSandboxModeChange ? (
          <div ref={sandboxRef} className="relative flex-shrink-0">
            <button
              type="button"
              aria-label={sandboxModeTooltip}
              aria-haspopup="menu"
              aria-expanded={sandboxDropdownOpen}
              disabled={!conversationId || editingQueuedTurnId !== null}
              onClick={() => {
                setActiveAttachmentTooltip(null);
                setSandboxDropdownOpen((open) => !open);
              }}
              onMouseEnter={(event) => {
                if (!sandboxDropdownOpen) {
                  showAttachmentTooltip(
                    "sandbox",
                    "deepspace-sandbox-mode-tooltip",
                    sandboxModeTooltip,
                    event.currentTarget,
                  );
                }
              }}
              onMouseLeave={() => setActiveAttachmentTooltip(null)}
              onFocus={(event) => {
                if (!sandboxDropdownOpen) {
                  showAttachmentTooltip(
                    "sandbox",
                    "deepspace-sandbox-mode-tooltip",
                    sandboxModeTooltip,
                    event.currentTarget,
                  );
                }
              }}
              onBlur={() => setActiveAttachmentTooltip(null)}
              aria-describedby={
                activeAttachmentTooltip?.kind === "sandbox"
                  ? "deepspace-sandbox-mode-tooltip"
                  : undefined
              }
              className={`deepspace-attachment-action ${
                sandboxDropdownOpen ? "deepspace-attachment-action--active" : ""
              }`}
            >
              <ShieldCheck size={16} />
            </button>

            <select
              value={sandboxMode ?? "workspace-write"}
              disabled={!conversationId || editingQueuedTurnId !== null}
              onChange={(event) => onSandboxModeChange(event.target.value)}
              aria-label="Sandbox mode"
              className="pointer-events-none sr-only"
              tabIndex={-1}
            >
              <option value="read-only">Read-only</option>
              <option value="workspace-write">Workspace</option>
              <option value="danger-full-access">Full access</option>
            </select>

            <AnimatePresence>
              {sandboxDropdownOpen && (
                <motion.div
                  initial={{ opacity: 0, y: 6, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 4, scale: 0.98 }}
                  transition={{ duration: 0.14, ease: "easeOut" }}
                  role="menu"
                  aria-label="Sandbox mode"
                  className="border-border bg-card text-card-foreground absolute bottom-full left-0 z-[100] mb-2 min-w-[220px] overflow-hidden rounded-xl border p-1 shadow-xl"
                >
                  {[
                    {
                      value: "read-only",
                      label: "Read-only",
                      desc: "Read in this workspace; edits and writes are blocked",
                    },
                    {
                      value: "workspace-write",
                      label: "Workspace",
                      desc: "Read and write only inside this workspace",
                    },
                    {
                      value: "danger-full-access",
                      label: "Full access",
                      desc: "Host paths available; risky shell actions need approval",
                    },
                  ].map((option) => {
                    const isSelected = (sandboxMode ?? "workspace-write") === option.value;
                    return (
                      <button
                        key={option.value}
                        type="button"
                        role="menuitemradio"
                        aria-checked={isSelected}
                        onClick={() => {
                          onSandboxModeChange(option.value);
                          setSandboxDropdownOpen(false);
                        }}
                        className={`flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors ${
                          isSelected
                            ? "bg-primary/10 text-foreground"
                            : "text-foreground hover:bg-muted/80"
                        }`}
                      >
                        <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
                          {isSelected ? (
                            <Check size={14} className="text-primary" />
                          ) : (
                            <span className="bg-muted-foreground/45 h-1.5 w-1.5 rounded-full" />
                          )}
                        </span>
                        <span className="flex min-w-0 flex-col">
                          <span className="text-[13px] font-semibold">{option.label}</span>
                          <span className="text-muted-foreground text-[11px] leading-4">
                            {option.desc}
                          </span>
                        </span>
                      </button>
                    );
                  })}
                  <div className="border-border mt-1 border-t px-2.5 py-2 text-[11px] leading-4">
                    {sandboxModeLimited ? (
                      <p className="text-amber-700 dark:text-amber-300">
                        Selected {sandboxMode}; active mode is {sandboxEffectiveMode ?? "unknown"}
                        {sandboxModeLimitReason === "agent_mode"
                          ? " because this agent mode narrows access."
                          : " because deployment policy caps access."}
                      </p>
                    ) : (
                      <p className="text-muted-foreground">
                        Active mode: {sandboxEffectiveMode ?? sandboxMode ?? "workspace-write"}.
                      </p>
                    )}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        ) : null}
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          onMouseEnter={(event) =>
            showAttachmentTooltip(
              "files",
              "deepspace-attach-files-tooltip",
              "Attach files or paste a screenshot",
              event.currentTarget,
            )
          }
          onMouseLeave={() => setActiveAttachmentTooltip(null)}
          onFocus={(event) =>
            showAttachmentTooltip(
              "files",
              "deepspace-attach-files-tooltip",
              "Attach files or paste a screenshot",
              event.currentTarget,
            )
          }
          onBlur={() => setActiveAttachmentTooltip(null)}
          disabled={!conversationId || editingQueuedTurnId !== null}
          className="deepspace-attachment-action"
          aria-label="Attach files from your device"
          aria-describedby={
            activeAttachmentTooltip?.kind === "files" ? "deepspace-attach-files-tooltip" : undefined
          }
        >
          <Paperclip size={16} />
        </button>
        <button
          type="button"
          onClick={() => void pasteFromClipboard()}
          onMouseEnter={(event) =>
            showAttachmentTooltip(
              "clipboard",
              "deepspace-paste-clipboard-tooltip",
              "Paste from the clipboard",
              event.currentTarget,
            )
          }
          onMouseLeave={() => setActiveAttachmentTooltip(null)}
          onFocus={(event) =>
            showAttachmentTooltip(
              "clipboard",
              "deepspace-paste-clipboard-tooltip",
              "Paste from the clipboard",
              event.currentTarget,
            )
          }
          onBlur={() => setActiveAttachmentTooltip(null)}
          disabled={!conversationId || editingQueuedTurnId !== null}
          className="deepspace-attachment-action"
          aria-label="Paste from the clipboard"
          aria-describedby={
            activeAttachmentTooltip?.kind === "clipboard"
              ? "deepspace-paste-clipboard-tooltip"
              : undefined
          }
        >
          <ClipboardPaste size={16} />
        </button>
        <button
          type="button"
          onClick={() => void openLibraryPicker()}
          onMouseEnter={(event) =>
            showAttachmentTooltip(
              "library",
              "deepspace-attach-library-tooltip",
              "Attach from Library",
              event.currentTarget,
            )
          }
          onMouseLeave={() => setActiveAttachmentTooltip(null)}
          onFocus={(event) =>
            showAttachmentTooltip(
              "library",
              "deepspace-attach-library-tooltip",
              "Attach from Library",
              event.currentTarget,
            )
          }
          onBlur={() => setActiveAttachmentTooltip(null)}
          disabled={!conversationId || editingQueuedTurnId !== null}
          className="deepspace-attachment-action"
          aria-label="Attach an existing Library file"
          aria-describedby={
            activeAttachmentTooltip?.kind === "library"
              ? "deepspace-attach-library-tooltip"
              : undefined
          }
        >
          <FolderOpen size={16} />
        </button>
      </div>
    </>
  );
}
