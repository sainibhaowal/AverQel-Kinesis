import { fetchWithAuth, getRequestTenantId, resolveApiUrl } from "@/lib/api";

export interface VoiceTranscript {
  text: string;
  provider?: string;
  model?: string;
}

export interface VoiceStatus {
  available: boolean;
  provider: string | null;
  model: string | null;
  streaming?: boolean;
  model_ready?: boolean;
}

function errorMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== "object") return null;
  const record = payload as Record<string, unknown>;
  const error = record.error;
  if (error && typeof error === "object") {
    const message = (error as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message.trim();
  }
  const detail = record.detail;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (detail && typeof detail === "object") {
    const message = (detail as Record<string, unknown>).message;
    if (typeof message === "string" && message.trim()) return message.trim();
  }
  return null;
}

export async function transcribeVoiceAudio(blob: Blob): Promise<VoiceTranscript> {
  const formData = new FormData();
  const mimeType = blob.type.split(";", 1)[0]?.trim().toLowerCase();
  const extension = mimeType === "audio/mp4" || mimeType === "audio/m4a" ? "m4a" : "webm";
  formData.append("file", blob, `dictation.${extension}`);

  const response = (await fetchWithAuth("/deepspace/voice/transcribe", {
    method: "POST",
    body: formData,
    _suppressGlobalErrorToast: true,
  })) as Response;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      errorMessage(payload) ?? `Voice transcription failed (HTTP ${response.status}).`,
    );
  }
  if (
    !payload ||
    typeof payload !== "object" ||
    typeof (payload as Record<string, unknown>).text !== "string"
  ) {
    throw new Error("The speech-to-text provider returned an invalid response.");
  }
  return payload as VoiceTranscript;
}

export async function getVoiceStatus(): Promise<VoiceStatus> {
  const response = (await fetchWithAuth("/deepspace/voice/status", {
    _suppressGlobalErrorToast: true,
  })) as Response;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      errorMessage(payload) ?? `Could not check voice availability (HTTP ${response.status}).`,
    );
  }
  if (
    !payload ||
    typeof payload !== "object" ||
    typeof (payload as Record<string, unknown>).available !== "boolean"
  ) {
    throw new Error("The voice availability check returned an invalid response.");
  }
  return payload as VoiceStatus;
}

export async function setupSherpaVoice(): Promise<void> {
  const response = (await fetchWithAuth("/deepspace/voice/setup", {
    method: "POST",
    _suppressGlobalErrorToast: true,
  })) as Response;
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    throw new Error(
      errorMessage(payload) ?? `Could not prepare local voice model (HTTP ${response.status}).`,
    );
  }
}

export function voiceStreamWebSocketUrl(): string {
  const endpoint = resolveApiUrl("/deepspace/voice/stream?format=f32le");
  const url = new URL(endpoint, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  const token = localStorage.getItem("averqel_token");
  const tenantId = getRequestTenantId(token);
  if (token) url.searchParams.set("token", token);
  if (tenantId) url.searchParams.set("tenant_id", tenantId);
  return url.toString();
}
