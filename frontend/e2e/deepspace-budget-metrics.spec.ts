import { expect, test } from "./fixtures";

const conversationId = "00000000-0000-0000-0000-000000000301";
const assistantMessageId = "00000000-0000-0000-0000-000000000002";

test.describe("DeepSpace adaptive budget visibility", () => {
  // A fresh isolated Next server needs extra time to compile this route.
  test.describe.configure({ timeout: 60_000 });

  test("renders budget metrics received from the stream", async ({ authenticatedPage }) => {
    let streamStarted = false;
    await authenticatedPage.route(
      `**/api/v1/deepspace/chats/${conversationId}/messages`,
      async (route) => {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            messages: streamStarted
              ? [
                  {
                    id: assistantMessageId,
                    role: "assistant",
                    content: "Metrics ready",
                    metadata_json: { status: "ready" },
                    created_at: "2026-11-29T12:00:00.000Z",
                  },
                ]
              : [],
          }),
        });
      },
    );
    await authenticatedPage.route("**/api/v1/deepspace/chats/stream", async (route) => {
      streamStarted = true;
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream; charset=utf-8",
        headers: { "Cache-Control": "no-cache" },
        body:
          `event: start\ndata: {"conversation_id":"${conversationId}","message_id":"${assistantMessageId}"}\n\n` +
          `event: delta\ndata: {"text":"Metrics ready"}\n\n` +
          `event: metrics\ndata: {"adaptiveHistoryBudgetTokens":2400,"adaptiveToolResultBudgetTokens":3600,"contextUsedTokens":1200,"contextLimit":16000}\n\n` +
          `event: done\ndata: {"conversation_id":"${conversationId}","message_id":"${assistantMessageId}","status":"ready"}\n\n`,
      });
    });

    await authenticatedPage.goto("/dashboard/deepspace");
    const composer = authenticatedPage.getByPlaceholder("Message DeepSpace...");
    await expect(composer.locator("xpath=ancestor::*[@aria-busy][1]")).toHaveAttribute(
      "aria-busy",
      "false",
    );
    await composer.fill("Show budget metrics");
    const sendButton = authenticatedPage.getByRole("button", { name: "Send message" });
    await expect(composer).toHaveValue("Show budget metrics");
    await expect(sendButton).toBeEnabled();
    await sendButton.click();
    await expect(authenticatedPage.getByText("Metrics ready", { exact: true })).toBeVisible();
    await expect(composer.locator("xpath=ancestor::*[@aria-busy][1]")).toHaveAttribute(
      "aria-busy",
      "false",
    );
    await authenticatedPage.getByRole("button", { name: "Show context usage details" }).click();
    await authenticatedPage.locator("details.deepspace-diagnostics-description > summary").click();
    // Match the current diagnostics label and prove both streamed values render.
    await expect(
      authenticatedPage.getByText(/Adaptive budgets: history 2,400/),
    ).toBeVisible();
    await expect(authenticatedPage.getByText(/tool results 3,600/)).toBeVisible();
  });
});
