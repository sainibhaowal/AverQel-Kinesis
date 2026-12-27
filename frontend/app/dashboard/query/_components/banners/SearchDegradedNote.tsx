"use client";

import { Info } from "lucide-react";

/** Subtle, non-alarming notice shown when retrieval fell back or ran partially. */
export default function SearchDegradedNote() {
  return (
    <p role="status" className="text-foreground/55 flex items-center gap-1.5 pt-1 text-xs">
      <Info aria-hidden="true" className="size-3.5 shrink-0" />
      <span>Search ran in partial or fallback mode; some workspace results may be incomplete.</span>
    </p>
  );
}
