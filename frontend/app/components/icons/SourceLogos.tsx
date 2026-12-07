"use client";

import React from "react";

interface SourceLogoProps {
  slug: string;
  className?: string;
}

export function SourceLogo({ slug, className = "h-6 w-6" }: SourceLogoProps) {
  switch (slug) {
    case "web-crawler":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Web Crawler">
          <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="1.75" />
          <ellipse cx="12" cy="12" rx="4" ry="9" stroke="currentColor" strokeWidth="1.5" />
          <path d="M3.5 9h17M3.5 15h17" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "git-repo":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Git Repositories">
          <circle cx="7" cy="6" r="2.25" stroke="currentColor" strokeWidth="1.75" />
          <circle cx="17" cy="8" r="2.25" stroke="currentColor" strokeWidth="1.75" />
          <circle cx="7" cy="18" r="2.25" stroke="currentColor" strokeWidth="1.75" />
          <path
            d="M7 8.25v7.5M17 10.25c0 3.25-3 4.25-10 4.25"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
        </svg>
      );
    case "youtube-transcript":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="YouTube">
          <rect
            x="2.5"
            y="5"
            width="19"
            height="14"
            rx="4"
            fill="#FF0000"
            fillOpacity="0.16"
            stroke="#FF4444"
            strokeWidth="1.75"
          />
          <path d="M10 9.25L15.5 12 10 14.75V9.25Z" fill="#FF4444" />
        </svg>
      );
    case "obsidian-vault":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Obsidian Vault">
          <path
            d="M12 2.5L5.5 8.5 7 18.5 12 21.5 18 16.5 17 7.5 12 2.5Z"
            fill="#8B5CF6"
            fillOpacity="0.2"
            stroke="#A78BFA"
            strokeWidth="1.75"
            strokeLinejoin="round"
          />
          <path
            d="M12 2.5L10.5 13.5 12 21.5M10.5 13.5L18 16.5"
            stroke="#A78BFA"
            strokeWidth="1.4"
          />
        </svg>
      );
    case "confluence":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Confluence">
          <path
            d="M4.5 14.5c2.5-3 6.5-3 10.5-.5l4-6c-5.5-3.5-11-3-14.5 2l0 4.5Z"
            fill="#2684FF"
            fillOpacity="0.22"
            stroke="#3B82F6"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <path
            d="M19.5 9.5c-2.5 3-6.5 3-10.5.5l-4 6c5.5 3.5 11 3 14.5-2V9.5Z"
            fill="#2684FF"
            fillOpacity="0.22"
            stroke="#60A5FA"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "paperless-ngx":
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Paperless-ngx">
          <path
            d="M6 3.5h8.5L19 8v12.5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-16a1 1 0 0 1 1-1Z"
            fill="#10B981"
            fillOpacity="0.16"
            stroke="#10B981"
            strokeWidth="1.75"
          />
          <path
            d="M14 3.5V8.5h5M8.5 12.5h7M8.5 16h5"
            stroke="#34D399"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" className={className} aria-label="Source">
          <rect
            x="4"
            y="4"
            width="16"
            height="16"
            rx="3"
            stroke="currentColor"
            strokeWidth="1.75"
          />
        </svg>
      );
  }
}
