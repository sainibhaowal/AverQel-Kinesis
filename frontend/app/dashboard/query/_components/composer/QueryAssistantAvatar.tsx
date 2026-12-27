"use client";

import { Bot } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";

export default function QueryAssistantAvatar() {
  const reduceMotion = useReducedMotion();

  return (
    <div
      aria-hidden="true"
      data-query-animated-bot
      className="relative mt-1.5 flex h-10 w-10 shrink-0 items-center justify-center sm:h-11 sm:w-11"
    >
      {!reduceMotion ? (
        <motion.span
          className="border-primary/35 absolute inset-0 rounded-full border"
          animate={{ scale: [0.92, 1.2], opacity: [0.55, 0] }}
          transition={{ duration: 2.2, ease: "easeOut", repeat: Infinity }}
        />
      ) : null}
      <div className="theme-accent-pill relative flex h-full w-full items-center justify-center rounded-full shadow-[0_8px_24px_-16px_rgba(45,212,191,0.65)]">
        <motion.span
          data-query-bot-glyph
          className="text-primary relative z-10 inline-flex size-[18px] items-center justify-center"
          animate={reduceMotion ? undefined : { scale: [1, 1.035, 1] }}
          transition={{ duration: 2.4, ease: "easeInOut", repeat: Infinity }}
          style={{ transformOrigin: "center" }}
        >
          <Bot size={18} strokeWidth={1.8} />
        </motion.span>
        <motion.span
          className="absolute top-[8px] right-[8px] size-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]"
          animate={
            reduceMotion ? undefined : { opacity: [0.55, 1, 0.55], scale: [0.85, 1.15, 0.85] }
          }
          transition={{ duration: 1.6, ease: "easeInOut", repeat: Infinity }}
        />
      </div>
    </div>
  );
}
