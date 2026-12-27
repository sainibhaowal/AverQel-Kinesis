"use client";

import { Calendar, Check, Clock, MapPin, Users, X } from "lucide-react";

export interface CalendarEventData {
  title: string;
  startTime?: string;
  endTime?: string;
  location?: string;
  attendees?: string[];
  description?: string;
  providerLabel?: string;
}

interface CalendarEventCardProps {
  data: CalendarEventData;
  busy?: boolean;
  readOnly?: boolean;
  onApprove?: () => void;
  onDeny?: () => void;
  className?: string;
}

export function CalendarEventCard({
  data,
  busy = false,
  readOnly = false,
  onApprove,
  onDeny,
  className = "",
}: CalendarEventCardProps) {
  return (
    <div
      data-testid="calendar-event-card"
      className={`border-glass-border bg-background/85 overflow-hidden rounded-2xl border shadow-sm ${className}`}
    >
      <div className="border-glass-border bg-foreground/[0.03] flex items-center justify-between border-b px-4 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400">
            <Calendar size={14} />
          </div>
          <div>
            <p className="text-foreground text-xs font-bold">{data.title || "Calendar Event"}</p>
            <p className="text-muted-foreground text-[10px]">
              Via {data.providerLabel || "Connected Calendar (MCP)"}
            </p>
          </div>
        </div>
        <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-400">
          {readOnly ? "Scheduled" : "Approval required"}
        </span>
      </div>

      <div className="space-y-2 px-4 py-3 text-xs">
        {data.startTime || data.endTime ? (
          <div className="text-foreground/90 flex items-center gap-2">
            <Clock size={13} className="text-muted-foreground shrink-0" />
            <span>
              {data.startTime || "TBD"}
              {data.endTime ? ` → ${data.endTime}` : ""}
            </span>
          </div>
        ) : null}
        {data.location ? (
          <div className="text-foreground/90 flex items-center gap-2">
            <MapPin size={13} className="text-muted-foreground shrink-0" />
            <span className="truncate">{data.location}</span>
          </div>
        ) : null}
        {data.attendees && data.attendees.length > 0 ? (
          <div className="flex items-start gap-2">
            <Users size={13} className="text-muted-foreground mt-0.5 shrink-0" />
            <div className="flex flex-wrap gap-1">
              {data.attendees.map((person, idx) => (
                <span
                  key={`${person}-${idx}`}
                  className="bg-foreground/10 text-foreground rounded-md px-2 py-0.5 text-[11px]"
                >
                  {person}
                </span>
              ))}
            </div>
          </div>
        ) : null}
        {data.description ? (
          <p className="text-muted-foreground border-glass-border border-t pt-2 text-[11px] leading-relaxed">
            {data.description}
          </p>
        ) : null}
      </div>

      {!readOnly && (onApprove || onDeny) ? (
        <div className="border-glass-border bg-foreground/[0.02] flex items-center justify-end gap-2 border-t px-4 py-2.5">
          {onDeny ? (
            <button
              type="button"
              disabled={busy}
              onClick={onDeny}
              className="border-glass-border text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition disabled:opacity-50"
            >
              <X size={13} />
              Cancel
            </button>
          ) : null}
          {onApprove ? (
            <button
              type="button"
              disabled={busy}
              onClick={onApprove}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-sm transition hover:brightness-110 disabled:opacity-50"
            >
              <Check size={13} />
              {busy ? "Scheduling..." : "Confirm Event"}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
