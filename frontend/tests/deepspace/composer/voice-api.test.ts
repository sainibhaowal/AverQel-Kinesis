import { beforeEach, describe, expect, it, vi } from "vitest";

const fetchWithAuth = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api", () => ({ fetchWithAuth }));

import { getVoiceStatus, transcribeVoiceAudio } from "@/app/dashboard/deepspace/_lib/api/voice-api";

describe("voice dictation API", () => {
  beforeEach(() => fetchWithAuth.mockReset());

  it("uploads a recording and returns the transcript without global error toasts", async () => {
    fetchWithAuth.mockResolvedValue(
      new Response(
        JSON.stringify({ text: "hello there", provider: "Gemini", model: "gemini-audio" }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );

    const result = await transcribeVoiceAudio(
      new Blob(["audio"], { type: "audio/webm;codecs=opus" }),
    );

    expect(result.text).toBe("hello there");
    expect(fetchWithAuth).toHaveBeenCalledOnce();
    const [url, options] = fetchWithAuth.mock.calls[0] as [
      string,
      RequestInit & { _suppressGlobalErrorToast?: boolean },
    ];
    expect(url).toBe("/deepspace/voice/transcribe");
    expect(options._suppressGlobalErrorToast).toBe(true);
    expect(options.body).toBeInstanceOf(FormData);
    expect((options.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("surfaces the backend's actionable message for a standard API error", async () => {
    fetchWithAuth.mockResolvedValue(
      new Response(
        JSON.stringify({
          error: {
            code: "SERVICE_UNAVAILABLE",
            message: "Add a speech-to-text provider in provider settings.",
          },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(transcribeVoiceAudio(new Blob(["audio"], { type: "audio/webm" }))).rejects.toThrow(
      "Add a speech-to-text provider in provider settings.",
    );
  });

  it("reports an unconfigured provider without making a transcription request", async () => {
    fetchWithAuth.mockResolvedValue(
      new Response(JSON.stringify({ available: false, provider: null, model: null }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    await expect(getVoiceStatus()).resolves.toEqual({
      available: false,
      provider: null,
      model: null,
    });
    expect(fetchWithAuth).toHaveBeenCalledWith("/deepspace/voice/status", {
      _suppressGlobalErrorToast: true,
    });
  });
});
