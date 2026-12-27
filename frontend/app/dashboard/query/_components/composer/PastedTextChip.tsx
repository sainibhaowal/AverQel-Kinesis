"use client";

import { ClipboardList, Maximize2, X } from "lucide-react";

export interface PastedTextBlock {
  id: string;
  text: string;
  lineCount: number;
}

interface PastedTextChipProps {
  block: PastedTextBlock;
  onExpandToInput: (id: string) => void;
  onRemove: (id: string) => void;
}

export default function PastedTextChip({ block, onExpandToInput, onRemove }: PastedTextChipProps) {
  const preview = block.text.replace(/\s+/g, " ").trim().slice(0, 42);

  return (
    <div
      className="border-primary/35 bg-primary/[0.06] text-foreground/85 flex max-w-full items-center gap-1.5 rounded-lg border border-dashed px-2 py-1 text-[11px]"
      title={block.text.slice(0, 500)}
    >
      <ClipboardList aria-hidden="true" className="text-primary size-3.5 shrink-0" />
      <span className="max-w-44 truncate font-medium">
        Pasted text ({block.lineCount} lines · {block.text.length.toLocaleString()} chars)
      </span>
      {preview ? (
        <span className="text-foreground/45 hidden max-w-28 truncate sm:inline">{preview}</span>
      ) : null}
      <button
        type="button"
        onClick={() => onExpandToInput(block.id)}
        aria-label="Expand pasted text into query box"
        title="Expand into query box"
        className="text-foreground/55 hover:text-foreground rounded p-0.5 transition"
      >
        <Maximize2 aria-hidden="true" className="size-3" />
      </button>
      <button
        type="button"
        onClick={() => onRemove(block.id)}
        aria-label="Remove pasted text"
        className="text-foreground/45 hover:text-foreground rounded p-0.5 transition"
      >
        <X aria-hidden="true" className="size-3" />
      </button>
    </div>
  );
}
