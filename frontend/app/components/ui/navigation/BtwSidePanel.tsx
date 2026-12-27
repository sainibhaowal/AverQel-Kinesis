"use client";

import { MessageSquareDashed, Send, Sparkles, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { fetchWithAuth } from "@/lib/api";

export interface BtwMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  model?: string;
}

export interface BtwSidePanelProps {
  isOpen: boolean;
  onClose: () => void;
  conversationId: string | null;
  endpoint: string | null;
  surfaceLabel: "DeepSpace" | "Query";
  selectedText?: string | null;
  onClearSelectedText?: () => void;
  initialQuestion?: string | null;
  onConsumeInitialQuestion?: () => void;
}

export default function BtwSidePanel({
  isOpen,
  onClose,
  conversationId,
  endpoint,
  surfaceLabel,
  selectedText,
  onClearSelectedText,
  initialQuestion,
  onConsumeInitialQuestion,
}: BtwSidePanelProps) {
  const [messages, setMessages] = useState<BtwMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const lastConvRef = useRef<string | null>(conversationId);

  // Reset ephemeral thread when switching conversations.
  useEffect(() => {
    if (lastConvRef.current !== conversationId) {
      lastConvRef.current = conversationId;
      queueMicrotask(() => {
        setMessages([]);
        setError(null);
        setDraft("");
      });
    }
  }, [conversationId]);

  const submitQuestion = useCallback(
    async (rawQuestion: string) => {
      const question = rawQuestion.trim();
      if (!question || loading) return;
      if (!conversationId || !endpoint) {
        setError(`Open or start a ${surfaceLabel} conversation first to ask a side question.`);
        return;
      }

      const historyPayload = messages.map((m) => ({ role: m.role, content: m.content }));
      const userMsg: BtwMessage = {
        id: `btw-u-${Date.now()}`,
        role: "user",
        content: question,
      };
      setMessages((prev) => [...prev, userMsg]);
      setDraft("");
      setError(null);
      setLoading(true);

      try {
        const res = await fetchWithAuth(endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            question,
            selected_text: selectedText || null,
            history: historyPayload,
          }),
        });
        if (!res.ok) {
          const detail = await res.text().catch(() => "");
          throw new Error(detail || `HTTP ${res.status}`);
        }
        const data = (await res.json()) as { answer?: string; model?: string };
        const assistantMsg: BtwMessage = {
          id: `btw-a-${Date.now()}`,
          role: "assistant",
          content: (data.answer || "").trim() || "(No answer returned.)",
          model: data.model,
        };
        setMessages((prev) => [...prev, assistantMsg]);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to answer side question.");
      } finally {
        setLoading(false);
      }
    },
    [conversationId, endpoint, loading, messages, selectedText, surfaceLabel],
  );

  useEffect(() => {
    if (!isOpen) return;
    if (initialQuestion && initialQuestion.trim()) {
      const q = initialQuestion.trim();
      onConsumeInitialQuestion?.();
      queueMicrotask(() => {
        void submitQuestion(q);
      });
    } else {
      inputRef.current?.focus();
    }
  }, [initialQuestion, isOpen, onConsumeInitialQuestion, submitQuestion]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <aside
      role="dialog"
      aria-label={`Ephemeral BTW side panel for ${surfaceLabel}`}
      className="border-border bg-surface-0/95 fixed top-16 right-4 bottom-4 z-[1150] flex w-[min(420px,calc(100vw-2rem))] flex-col rounded-2xl border shadow-2xl backdrop-blur-xl"
    >
      <div className="border-border flex items-center justify-between gap-2 border-b px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <MessageSquareDashed size={16} className="text-primary shrink-0" />
          <div className="min-w-0">
            <h2 className="text-foreground truncate text-sm font-semibold">BTW · Side Question</h2>
            <p className="text-muted-foreground truncate text-[11px]">
              Linked to {surfaceLabel} · Ephemeral (not saved to main chat)
            </p>
          </div>
        </div>
        <div className="flex items-center gap-1">
          {messages.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setMessages([]);
                setError(null);
              }}
              aria-label="Clear side-question thread"
              title="Clear thread"
              className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition-colors"
            >
              <Trash2 size={14} />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close BTW side panel"
            title="Close (Esc)"
            className="text-muted-foreground hover:bg-surface-2 hover:text-foreground rounded-lg p-1.5 transition-colors"
          >
            <X size={15} />
          </button>
        </div>
      </div>

      {selectedText && (
        <div className="border-border bg-surface-1/70 mx-3 mt-3 flex items-start justify-between gap-2 rounded-xl border px-3 py-2 text-xs">
          <div className="min-w-0">
            <span className="text-primary text-[10px] font-semibold tracking-wide uppercase">
              Highlighted Context
            </span>
            <p className="text-foreground mt-0.5 line-clamp-3 break-words">{selectedText}</p>
          </div>
          {onClearSelectedText && (
            <button
              type="button"
              onClick={onClearSelectedText}
              aria-label="Remove highlighted snippet"
              className="text-muted-foreground hover:text-foreground shrink-0 rounded p-0.5"
            >
              <X size={12} />
            </button>
          )}
        </div>
      )}

      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3 text-sm">
        {messages.length === 0 && !loading && (
          <div className="text-muted-foreground flex h-full flex-col items-center justify-center gap-2 text-center text-xs">
            <Sparkles size={18} className="text-primary/70" />
            <p className="max-w-[260px]">
              Ask a quick side question using your current {surfaceLabel} context without cluttering
              your main thread.
            </p>
          </div>
        )}
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={
              msg.role === "user"
                ? "bg-primary/12 text-foreground ml-6 rounded-xl px-3 py-2 text-[13px]"
                : "border-border bg-surface-1/80 text-foreground mr-4 rounded-xl border px-3 py-2 text-[13px]"
            }
          >
            <div className="leading-relaxed break-words whitespace-pre-wrap">{msg.content}</div>
            {msg.model && <div className="text-muted-foreground mt-1 text-[10px]">{msg.model}</div>}
          </div>
        ))}
        {loading && (
          <div className="border-border bg-surface-1/60 text-muted-foreground mr-4 rounded-xl border px-3 py-2 text-xs">
            Thinking...
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
            {error}
          </div>
        )}
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submitQuestion(draft);
        }}
        className="border-border border-t p-3"
      >
        <div className="border-border bg-surface-1 flex items-end gap-2 rounded-xl border px-3 py-2">
          <textarea
            ref={inputRef}
            rows={2}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void submitQuestion(draft);
              }
            }}
            placeholder={
              conversationId
                ? "Ask a quick /btw question..."
                : `Start a ${surfaceLabel} chat first...`
            }
            className="text-foreground placeholder:text-muted-foreground max-h-28 flex-1 resize-none bg-transparent text-xs outline-none"
          />
          <button
            type="submit"
            disabled={!draft.trim() || loading}
            aria-label="Send side question"
            className="bg-primary text-primary-foreground inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition-opacity disabled:opacity-40"
          >
            <Send size={13} />
          </button>
        </div>
      </form>
    </aside>
  );
}
