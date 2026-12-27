"use client";

import { Mail, Send, X } from "lucide-react";

export interface EmailComposeData {
  to: string[];
  cc?: string[];
  subject: string;
  body: string;
  providerLabel?: string;
}

interface EmailComposeCardProps {
  data: EmailComposeData;
  busy?: boolean;
  readOnly?: boolean;
  onApprove?: () => void;
  onDeny?: () => void;
  className?: string;
}

export function EmailComposeCard({
  data,
  busy = false,
  readOnly = false,
  onApprove,
  onDeny,
  className = "",
}: EmailComposeCardProps) {
  return (
    <div
      data-testid="email-compose-card"
      className={`border-glass-border bg-background/85 overflow-hidden rounded-2xl border shadow-sm ${className}`}
    >
      <div className="border-glass-border bg-foreground/[0.03] flex items-center justify-between border-b px-4 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/15 text-sky-400">
            <Mail size={14} />
          </div>
          <div>
            <p className="text-foreground text-xs font-bold">
              {readOnly ? "Email Draft" : "Review & Send Email"}
            </p>
            <p className="text-muted-foreground text-[10px]">
              Via {data.providerLabel || "Connected Mail (MCP)"}
            </p>
          </div>
        </div>
        <span className="rounded-full bg-sky-500/10 px-2 py-0.5 text-[10px] font-semibold text-sky-400">
          {readOnly ? "Draft" : "Approval required"}
        </span>
      </div>

      <div className="divide-glass-border divide-y px-4 text-xs">
        <div className="flex items-center gap-2 py-2">
          <span className="text-muted-foreground w-14 shrink-0 font-semibold">To:</span>
          <div className="flex flex-wrap gap-1">
            {(data.to.length > 0 ? data.to : ["(unspecified)"]).map((addr, idx) => (
              <span
                key={`${addr}-${idx}`}
                className="bg-foreground/10 text-foreground rounded-md px-2 py-0.5 text-[11px] font-medium"
              >
                {addr}
              </span>
            ))}
          </div>
        </div>
        {data.cc && data.cc.length > 0 ? (
          <div className="flex items-center gap-2 py-2">
            <span className="text-muted-foreground w-14 shrink-0 font-semibold">Cc:</span>
            <span className="text-foreground/85 text-[11px]">{data.cc.join(", ")}</span>
          </div>
        ) : null}
        <div className="flex items-center gap-2 py-2">
          <span className="text-muted-foreground w-14 shrink-0 font-semibold">Subject:</span>
          <span className="text-foreground font-semibold">{data.subject || "(No subject)"}</span>
        </div>
        <div className="py-3">
          <p className="text-foreground/90 max-h-48 overflow-y-auto text-xs leading-relaxed whitespace-pre-wrap">
            {data.body || "(Empty message body)"}
          </p>
        </div>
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
              className="bg-primary text-primary-foreground inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-bold shadow-sm transition hover:brightness-110 disabled:opacity-50"
            >
              <Send size={13} />
              {busy ? "Sending..." : "Send Email"}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
