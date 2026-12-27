import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  parseSharedWidgetPayload,
  SharedRichWidgetCard,
} from "@/app/components/ui/data-display/RichWidgetCards";
import DeepSpaceMarkdownRenderer from "@/app/dashboard/deepspace/_components/visuals/DeepSpaceMarkdownRenderer";
import MarkdownRenderer from "@/app/dashboard/query/_components/messages/MarkdownRenderer";

const SAMPLE_PAYLOADS: Array<{ kind: string; testId: string; json: Record<string, unknown> }> = [
  {
    kind: "email-compose",
    testId: "email-compose-card",
    json: {
      card_type: "email-compose",
      to: ["alice@example.com"],
      subject: "Q4 Review",
      body: "Attached is the Q4 report.",
    },
  },
  {
    kind: "calendar-event",
    testId: "calendar-event-card",
    json: {
      card_type: "calendar-event",
      title: "Architecture Sync",
      startTime: "2026-12-08T10:00:00Z",
      location: "Room 4B",
    },
  },
  {
    kind: "weather-card",
    testId: "weather-card",
    json: {
      card_type: "weather-card",
      location: "San Francisco",
      temperature: 18,
      condition: "Partly Cloudy",
      humidity: "65%",
    },
  },
  {
    kind: "twitter-card",
    testId: "twitter-card",
    json: {
      card_type: "twitter-card",
      authorName: "AverQel",
      handle: "averqel",
      content: "Kinesis v1.0.2 is live!",
      likes: 128,
    },
  },
  {
    kind: "pricing-card",
    testId: "pricing-card",
    json: {
      card_type: "pricing-card",
      tier: "Pro",
      price: "$29",
      interval: "month",
      features: ["Unlimited local queries", "MCP Connectors"],
      highlighted: true,
    },
  },
  {
    kind: "github-stars-button",
    testId: "github-stars-button",
    json: {
      card_type: "github-stars-button",
      repo: "averqel/kinesis",
      stars: "4.2k",
    },
  },
  {
    kind: "author-tooltip",
    testId: "author-tooltip",
    json: {
      card_type: "author-tooltip",
      name: "Dr. Ada Lovelace",
      role: "Principal Engineer",
      handle: "ada",
    },
  },
  {
    kind: "holo-card",
    testId: "holo-card",
    json: {
      card_type: "holo-card",
      title: "Kinesis Runtime",
      badge: "Local AI",
      description: "Zero-broker desktop intelligence.",
    },
  },
  {
    kind: "raised-button",
    testId: "raised-button",
    json: {
      card_type: "raised-button",
      label: "Open Docs",
      href: "https://kinesis.averqel.com/docs",
    },
  },
];

describe("Shared RichWidgetCards across DeepSpace and Query", () => {
  it.each(SAMPLE_PAYLOADS)("parses and renders $kind", ({ testId, json }) => {
    const parsed = parseSharedWidgetPayload(JSON.stringify(json));
    expect(parsed).not.toBeNull();
    render(<SharedRichWidgetCard widget={parsed!} />);
    expect(screen.getByTestId(testId)).toBeTruthy();
  });

  it("renders shared cards inside DeepSpaceMarkdownRenderer and Query MarkdownRenderer", () => {
    const markdown = [
      "```card",
      JSON.stringify({
        card_type: "weather-card",
        location: "Tokyo",
        temperature: 21,
        condition: "Sunny",
      }),
      "```",
      "",
      "```widget",
      JSON.stringify({
        card_type: "pricing-card",
        tier: "Team",
        price: "$79",
        features: ["Shared workspace"],
      }),
      "```",
    ].join("\n");

    const { unmount } = render(
      <DeepSpaceMarkdownRenderer content={markdown} messageId="ds-msg-1" />,
    );
    expect(screen.getByTestId("weather-card")).toBeTruthy();
    expect(screen.getByTestId("pricing-card")).toBeTruthy();
    unmount();

    render(<MarkdownRenderer content={markdown} messageId="q-msg-1" />);
    expect(screen.getByTestId("weather-card")).toBeTruthy();
    expect(screen.getByTestId("pricing-card")).toBeTruthy();
  });
});
