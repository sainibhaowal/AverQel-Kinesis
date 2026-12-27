"use client";

import { Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

interface TableFullscreenWrapperProps {
  children: ReactNode;
}

export default function TableFullscreenWrapper({ children }: TableFullscreenWrapperProps) {
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    if (!fullscreen) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setFullscreen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [fullscreen]);

  return (
    <>
      <div className="group relative my-2">
        <button
          type="button"
          onClick={() => setFullscreen(true)}
          aria-label="Expand table fullscreen"
          title="Expand table fullscreen"
          className="border-glass-border bg-surface-0/90 text-foreground/60 hover:text-foreground absolute top-2 right-2 z-10 inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[10px] font-medium opacity-0 backdrop-blur-sm transition group-hover:opacity-100 focus:opacity-100"
        >
          <Maximize2 aria-hidden="true" className="size-3" />
          <span>Expand</span>
        </button>
        {children}
      </div>

      {fullscreen ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Expanded table view"
          className="fixed inset-0 z-50 flex flex-col bg-black/80 p-4 backdrop-blur-md sm:p-6"
          onClick={() => setFullscreen(false)}
        >
          <div
            className="border-glass-border bg-surface-0 flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="border-glass-border flex items-center justify-between border-b px-4 py-2.5">
              <span className="text-foreground/75 text-xs font-semibold tracking-wider uppercase">
                Table View
              </span>
              <button
                type="button"
                onClick={() => setFullscreen(false)}
                aria-label="Close fullscreen table"
                className="border-glass-border text-foreground/75 hover:text-foreground inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium transition"
              >
                <Minimize2 aria-hidden="true" className="size-3.5" />
                <span>Close</span>
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-auto p-4">{children}</div>
          </div>
        </div>
      ) : null}
    </>
  );
}
