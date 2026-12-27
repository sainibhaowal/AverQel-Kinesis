"use client";

import { MessageSquareDashed, Quote } from "lucide-react";
import { useCallback, useRef, useState, type ReactNode } from "react";

interface QuoteSelectionLayerProps {
  enabled: boolean;
  onQuote?: (text: string) => void;
  onBtw?: (text: string) => void;
  children: ReactNode;
}

interface SelectionPopover {
  text: string;
  top: number;
  left: number;
}

const MAX_QUOTE_CHARS = 600;

function normalizeSelection(raw: string): string {
  const collapsed = raw.replace(/\s+/g, " ").trim();
  if (!collapsed) return "";
  return collapsed.length > MAX_QUOTE_CHARS
    ? `${collapsed.slice(0, MAX_QUOTE_CHARS - 1).trimEnd()}…`
    : collapsed;
}

export default function QuoteSelectionLayer({
  enabled,
  onQuote,
  onBtw,
  children,
}: QuoteSelectionLayerProps) {
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [popover, setPopover] = useState<SelectionPopover | null>(null);

  const refreshSelection = useCallback(() => {
    if (!enabled || !onQuote || !rootRef.current) {
      setPopover(null);
      return;
    }
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) {
      setPopover(null);
      return;
    }
    const range = selection.getRangeAt(0);
    if (!rootRef.current.contains(range.commonAncestorContainer)) {
      setPopover(null);
      return;
    }
    const text = normalizeSelection(selection.toString());
    if (text.length < 3) {
      setPopover(null);
      return;
    }
    const rect = range.getBoundingClientRect();
    const containerRect = rootRef.current.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      setPopover(null);
      return;
    }
    setPopover({
      text,
      top: Math.max(0, rect.top - containerRect.top - 36),
      left: Math.max(0, Math.min(containerRect.width - 140, rect.left - containerRect.left)),
    });
  }, [enabled, onQuote]);

  return (
    <div ref={rootRef} onMouseUp={refreshSelection} onKeyUp={refreshSelection} className="relative">
      {children}
      {enabled && popover && (onQuote || onBtw) ? (
        <div
          style={{ top: popover.top, left: popover.left }}
          className="absolute z-20 flex items-center gap-1.5"
        >
          {onQuote && (
            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                onQuote(popover.text);
                window.getSelection()?.removeAllRanges();
                setPopover(null);
              }}
              className="border-glass-border bg-surface-0/95 text-foreground hover:border-primary/40 hover:text-primary inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium shadow-lg backdrop-blur-md transition"
            >
              <Quote aria-hidden="true" className="size-3" />
              <span>Ask about this</span>
            </button>
          )}
          {onBtw && (
            <button
              type="button"
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                onBtw(popover.text);
                window.getSelection()?.removeAllRanges();
                setPopover(null);
              }}
              className="border-glass-border bg-surface-0/95 text-foreground hover:border-primary/40 hover:text-primary inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium shadow-lg backdrop-blur-md transition"
            >
              <MessageSquareDashed aria-hidden="true" className="size-3" />
              <span>Ask BTW</span>
            </button>
          )}
        </div>
      ) : null}
    </div>
  );
}
