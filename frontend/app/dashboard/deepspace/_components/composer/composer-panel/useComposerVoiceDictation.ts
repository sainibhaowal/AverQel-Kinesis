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

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function useComposerVoiceDictation(deps: Record<string, any>) {
  const {
    actionsMenuOpen,
    actionsMenuRef,
    audioContextRef,
    isRecordingVoice,
    isTranscribingVoice,
    mediaRecorderRef,
    queryRef,
    queueSplitMenuOpen,
    queueSplitMenuRef,
    setActionsMenuOpen,
    setIsRecordingVoice,
    setIsTranscribingVoice,
    setLiveVoicePreview,
    setQueueSplitMenuOpen,
    setRecordingSeconds,
    setVoiceLevels,
    voiceBaseQueryRef,
    voiceChunksRef,
    voiceCommittedRef,
    voiceProcessorRef,
    voiceRafRef,
    voiceSocketRef,
    voiceStreamRef,
    voiceTimerRef,
    onQueryChange,
  } = deps;
  const stopVoiceMeters = useCallback(() => {
    if (voiceRafRef.current !== null) {
      window.cancelAnimationFrame(voiceRafRef.current);
      voiceRafRef.current = null;
    }
    if (voiceTimerRef.current !== null) {
      window.clearInterval(voiceTimerRef.current);
      voiceTimerRef.current = null;
    }
    if (voiceProcessorRef.current) {
      try {
        voiceProcessorRef.current.disconnect();
      } catch {
        // ignore
      }
      voiceProcessorRef.current = null;
    }
    if (audioContextRef.current) {
      void audioContextRef.current.close().catch(() => undefined);
      audioContextRef.current = null;
    }
    if (voiceStreamRef.current) {
      voiceStreamRef.current.getTracks().forEach((track: MediaStreamTrack) => track.stop());
      voiceStreamRef.current = null;
    }
    setVoiceLevels(Array(14).fill(0.18));
    setLiveVoicePreview("");
  }, []);

  useEffect(() => {
    return () => {
      stopVoiceMeters();
      if (voiceSocketRef.current) {
        try {
          voiceSocketRef.current.close();
        } catch {
          // ignore
        }
        voiceSocketRef.current = null;
      }
    };
  }, [stopVoiceMeters]);

  const toggleVoiceDictation = useCallback(async () => {
    if (isTranscribingVoice) return;
    if (isRecordingVoice) {
      stopVoiceMeters();
      setIsRecordingVoice(false);
      if (voiceSocketRef.current) {
        const ws = voiceSocketRef.current;
        if (ws.readyState === WebSocket.OPEN) {
          try {
            ws.send(JSON.stringify({ type: "stop" }));
          } catch {
            ws.close();
          }
        } else {
          ws.close();
        }
        voiceSocketRef.current = null;
        return;
      }
      if (mediaRecorderRef.current) {
        mediaRecorderRef.current.stop();
      }
      return;
    }
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      toast.error("Voice recording is not supported in this browser.");
      return;
    }
    try {
      const voiceStatus = await getVoiceStatus();
      if (!voiceStatus.available) {
        toast.error(
          "Voice dictation is not configured. Add a Google or OpenAI provider in settings.",
        );
        return;
      }

      if (voiceStatus.streaming) {
        if (!voiceStatus.model_ready) {
          setIsTranscribingVoice(true);
          try {
            await setupSherpaVoice();
          } finally {
            setIsTranscribingVoice(false);
          }
        }

        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        voiceStreamRef.current = stream;
        setRecordingSeconds(0);
        setLiveVoicePreview("");
        voiceBaseQueryRef.current = queryRef.current.trimEnd();
        voiceCommittedRef.current = "";

        const ws = new WebSocket(voiceStreamWebSocketUrl());
        ws.binaryType = "arraybuffer";
        voiceSocketRef.current = ws;

        const joinPrompt = (partial: string) => {
          const parts = [voiceBaseQueryRef.current, voiceCommittedRef.current, partial]
            .map((p) => p.trim())
            .filter(Boolean);
          onQueryChange(parts.join(" "));
        };

        ws.onmessage = (event) => {
          if (typeof event.data !== "string") return;
          try {
            const msg = JSON.parse(event.data) as {
              type?: string;
              text?: string;
              message?: string;
            };
            if (msg.type === "partial" && typeof msg.text === "string") {
              setLiveVoicePreview(msg.text);
              joinPrompt(msg.text);
            } else if (msg.type === "final" && typeof msg.text === "string") {
              voiceCommittedRef.current = [voiceCommittedRef.current, msg.text.trim()]
                .filter(Boolean)
                .join(" ");
              setLiveVoicePreview("");
              joinPrompt("");
            } else if (msg.type === "done") {
              ws.close();
            } else if (msg.type === "error") {
              toast.error(msg.message || "Voice streaming failed.");
              stopVoiceMeters();
              setIsRecordingVoice(false);
              ws.close();
            }
          } catch {
            // ignore malformed frame
          }
        };

        ws.onerror = () => {
          toast.error("Local voice stream connection failed.");
          stopVoiceMeters();
          setIsRecordingVoice(false);
        };

        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        const ctx = new AudioCtx();
        if (ctx.state === "suspended") {
          void ctx.resume().catch(() => undefined);
        }
        audioContextRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);

        // Waveform meter
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        analyser.smoothingTimeConstant = 0.7;
        source.connect(analyser);
        const bins = new Uint8Array(analyser.frequencyBinCount);
        const barCount = 14;
        const tick = () => {
          analyser.getByteFrequencyData(bins);
          const nextLevels: number[] = [];
          const step = Math.max(1, Math.floor(bins.length / barCount));
          for (let i = 0; i < barCount; i += 1) {
            const raw = bins[Math.min(bins.length - 1, i * step)] ?? 0;
            nextLevels.push(Math.max(0.18, Math.min(1, raw / 160)));
          }
          setVoiceLevels(nextLevels);
          voiceRafRef.current = window.requestAnimationFrame(tick);
        };
        voiceRafRef.current = window.requestAnimationFrame(tick);

        // 16 kHz mono PCM streamer
        const processor = ctx.createScriptProcessor(2048, 1, 1);
        voiceProcessorRef.current = processor;
        const inputRate = ctx.sampleRate || 48000;
        const targetRate = 16000;
        processor.onaudioprocess = (ev) => {
          if (ws.readyState !== WebSocket.OPEN) return;
          const input = ev.inputBuffer.getChannelData(0);
          if (inputRate === targetRate) {
            ws.send(new Float32Array(input).buffer);
            return;
          }
          const ratio = inputRate / targetRate;
          const outLen = Math.max(1, Math.floor(input.length / ratio));
          const resampled = new Float32Array(outLen);
          for (let i = 0; i < outLen; i += 1) {
            const idx = i * ratio;
            const lo = Math.floor(idx);
            const hi = Math.min(input.length - 1, lo + 1);
            const frac = idx - lo;
            resampled[i] = input[lo] * (1 - frac) + input[hi] * frac;
          }
          ws.send(resampled.buffer);
        };
        source.connect(processor);
        processor.connect(ctx.destination);

        voiceTimerRef.current = window.setInterval(() => {
          setRecordingSeconds((prev: number) => prev + 1);
        }, 1000);
        setIsRecordingVoice(true);
        return;
      }

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      voiceChunksRef.current = [];
      setRecordingSeconds(0);

      try {
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (AudioCtx) {
          const ctx = new AudioCtx();
          if (ctx.state === "suspended") {
            void ctx.resume().catch(() => undefined);
          }
          const source = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 64;
          analyser.smoothingTimeConstant = 0.7;
          source.connect(analyser);
          audioContextRef.current = ctx;
          const bins = new Uint8Array(analyser.frequencyBinCount);
          const barCount = 14;
          const tick = () => {
            analyser.getByteFrequencyData(bins);
            const nextLevels: number[] = [];
            const step = Math.max(1, Math.floor(bins.length / barCount));
            for (let i = 0; i < barCount; i += 1) {
              const raw = bins[Math.min(bins.length - 1, i * step)] ?? 0;
              nextLevels.push(Math.max(0.18, Math.min(1, raw / 160)));
            }
            setVoiceLevels(nextLevels);
            voiceRafRef.current = window.requestAnimationFrame(tick);
          };
          voiceRafRef.current = window.requestAnimationFrame(tick);
        }
      } catch {
        // Fallback: keep baseline bars if Web Audio API is unavailable
      }

      voiceTimerRef.current = window.setInterval(() => {
        setRecordingSeconds((prev: number) => prev + 1);
      }, 1000);

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          voiceChunksRef.current.push(event.data);
        }
      };
      recorder.onstop = async () => {
        stopVoiceMeters();
        stream.getTracks().forEach((track: MediaStreamTrack) => track.stop());
        const blob = new Blob(voiceChunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });
        voiceChunksRef.current = [];
        if (blob.size === 0) return;
        setIsTranscribingVoice(true);
        try {
          const result = await transcribeVoiceAudio(blob);
          const transcript = result.text.trim();
          if (transcript) {
            const current = queryRef.current;
            onQueryChange(current ? `${current.trimEnd()} ${transcript}` : transcript);
          }
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Voice transcription failed.");
        } finally {
          setIsTranscribingVoice(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setIsRecordingVoice(true);
    } catch (err) {
      stopVoiceMeters();
      toast.error(err instanceof Error ? err.message : "Microphone access denied.");
    }
  }, [isRecordingVoice, isTranscribingVoice, onQueryChange, stopVoiceMeters]);

  return {
    stopVoiceMeters,
    toggleVoiceDictation,
  };
}
