import {
  normalizeMarkdown,
  splitIncrementalMarkdownBlocks,
} from "@/app/dashboard/deepspace/_lib/modules/markdown";

describe("DeepSpace markdown normalization", () => {
  it("handles a research answer with a wide table and sources without recursion", () => {
    const content = `## Latest OpenAI API changes

| Date (2026) | Change | What it means |
| --- | --- | --- |
| Sep 10 | Agents API public beta | Durable sessions and tools. |
| Sep 8 | Prompt-cache diagnostics | Troubleshoot cache misses. |
| Sep 3 | New long-running work controls | Continue tools asynchronously. |

### Sources

[R1] [Changelog](https://developers.openai.com/api/docs/changelog)
[R2] [Release Notes](https://openai.com/products/release-notes/) — search snippet only
[7] [Changelog](https://developers.openai.com/api/docs/changelog)`;

    expect(() => normalizeMarkdown(content)).not.toThrow();
    expect(normalizeMarkdown(content)).toContain("| Date (2026) | Change | What it means |");
  });
  it("recovers a compact two-column table with an embedded separator", () => {
    const normalized = normalizeMarkdown(
      "| Detail | Value ||---| | Current Temp | 18.4 °C || Feels Like | ~18 °C || Conditions | Overcast / Light rain | | Wind | West, 18 km/h | | Humidity | 65% |",
    );

    expect(normalized).toContain("| Detail | Value |");
    expect(normalized).toContain("| --- | --- |");
    expect(normalized).toContain("| Current Temp | 18.4 °C |");
    expect(normalized).toContain("| Conditions | Overcast / Light rain |");
    expect(normalized).not.toContain("||---|");
  });

  it("recovers provider tables whose rows and separator are emitted on one line", () => {
    const normalized = normalizeMarkdown(
      "| Game | Release | Genre | |------|---------| | **Avowed** | Feb 18, 2025 | RPG (Game Pass) | | **Monster Hunter Wilds** | Feb 28, 2025 | Action | | **Battlefield 6** | 2025 | FPS (top player-rated) | | **Cronos: The New Dawn** | Sep 5, 2025 | Horror | | **Borderlands 4** | 2025 | Shooter |",
    );

    expect(normalized).toContain("| Game | Release | Genre |");
    expect(normalized).toContain("| **Avowed** | Feb 18, 2025 | RPG (Game Pass) |");
    expect(normalized).toContain("| **Borderlands 4** | 2025 | Shooter |");
  });

  it("renders complete compact-table rows while omitting an incomplete streamed row", () => {
    const partial =
      "| Metric | New Guidance | Prior Guidance | Change | |---|---|---|---| | Adjusted EPS | ~$11.50 | $10.65-$10.75 | ~+7% | | Adjusted EBITDA | ~$70M | $750M-$755M | ~+2% | | Revenue | ~$7.375B | $7.2B-$7.3B | +1% | | Dividend per share | $0.37 | —";

    const normalized = normalizeMarkdown(partial, { streaming: true });

    expect(normalized).toContain("| Metric | New Guidance | Prior Guidance | Change |");
    expect(normalized).toContain("| --- | --- | --- | --- |");
    expect(normalized).toContain("| Revenue | ~$7.375B | $7.2B-$7.3B | +1% |");
    expect(normalized).not.toContain("Dividend per share");
  });

  it("keeps a compact table structured when its separator runs into the first row", () => {
    const partial =
      "| Metric | FY2027 New Guidance | FY2027 Prior Guidance | Change | |---|---|---|---| Adjusted EPS | ~$11.50 | $10.65-$10.75 | ~+7% | | Adjusted EBITDA | ~$70M | $750M-$755M | +2% | | Revenue | ~$7.375B | $7.2B-$7.3B | +1% | | Dividend per share | $0.37 | — | Declared Dec 3, 2026 | | Dividend payable date | Jan 27, 2027 | — | — | | Dividend record date | Jan 13, 2027 | —";

    const normalized = normalizeMarkdown(partial, { streaming: true });

    expect(normalized).toContain(
      "| Metric | FY2027 New Guidance | FY2027 Prior Guidance | Change |",
    );
    expect(normalized).toContain("| --- | --- | --- | --- |");
    expect(normalized).toContain("| Adjusted EPS | ~$11.50 | $10.65-$10.75 | ~+7% |");
    expect(normalized).toContain("| Dividend payable date | Jan 27, 2027 | — | — |");
    expect(normalized).not.toContain("Dividend record date");
  });

  it("recovers indexed repository rows when the source omitted the index header", () => {
    const normalized = normalizeMarkdown(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |---|------------|--------|------------|--------|--------|----------------|----|----|------------|1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );

    expect(normalized).toContain(
      "| # | Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |",
    );
    expect(normalized).toContain(
      "| 1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |",
    );
    expect(normalized).toContain(
      "| 2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );
  });

  it("joins a table header and separator when a provider inserts a blank line", () => {
    const normalized = normalizeMarkdown(
      "| Section | What's Inside |\n\n|---|---------------| | 1 | **PET Scans** — hospital imaging | | 2 | **Theranostics** — targeted therapy |",
    );

    expect(normalized).toBe(
      "| Section | What's Inside |\n| --- | --- |\n| 1 | **PET Scans** — hospital imaging |\n| 2 | **Theranostics** — targeted therapy |",
    );
  });

  it("repairs compact numbered sources and renders sequential numbering", () => {
    const normalized = normalizeMarkdown(
      "1. **First source** - brave site2. **Second source** - Google site3. **Third source** - Reuters\n\n- supporting detail",
    );

    expect(normalized).toContain("1. **First source**");
    expect(normalized).toContain("2. **Second source**");
    expect(normalized).toContain("3. **Third source**");
    expect(normalized).not.toContain("site2.");
  });

  it("recovers a repository table with an inline separator and rows", () => {
    const normalized = normalizeMarkdown(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |---|------------|--------|------------|--------|--------|----------------|----|----|------------|1 | Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |2 | Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );

    expect(normalized).toContain(
      "| Repository | Full Name | Description | Language | Private? | Default Branch | Stars | Forks | Open Issues |",
    );
    expect(normalized).toContain(
      "| Aurelinx | sainibhaowal/Aurelinx | Enterprise HR platform | JavaScript | No | main | 0 | 0 | 0 |",
    );
    expect(normalized).toContain(
      "| Revelith | sainibhaowal/Revelith | Model proxy | TypeScript | No | main | 0 | 0 | 0 |",
    );
  });

  it("unwraps an outer ```markdown wrapper while streaming before the closing fence arrives", () => {
    const partial =
      "```markdown\n## Streaming Title\n\nHere is **bold** text\n\n```python\n# keep comment\n```";
    const normalized = normalizeMarkdown(partial, { streaming: true });

    expect(normalized.startsWith("## Streaming Title")).toBe(true);
    expect(normalized).toContain("```python\n# keep comment\n```");
  });

  it("preserves unclosed fenced code blocks verbatim without prose normalization while streaming", () => {
    const partial = "Intro text\n\n```python\n# comment\nx = **not_bold\n| a | b |";
    const normalized = normalizeMarkdown(partial, { streaming: true });

    expect(normalized).toBe(partial);
  });

  it("does not mutate an incomplete strong marker on the trailing streaming line", () => {
    const partial = "First line.\n\nHere is **bold";
    const normalized = normalizeMarkdown(partial, { streaming: true });

    expect(normalized).toBe(partial);
  });

  it("splits completed blocks into stable-keyed frozen blocks while keeping the trailing tail", () => {
    const doc =
      "# Heading\n\nFirst paragraph.\n\n```ts\nconst a = 1;\n\nconst b = 2;\n```\n\nTail paragraph.";
    const split = splitIncrementalMarkdownBlocks(doc, 2);

    expect(split.frozen.map((block) => block.key)).toEqual(["block-0", "block-11"]);
    expect(split.frozen[0]?.text).toBe("# Heading");
    expect(split.frozen[1]?.text).toBe("First paragraph.");
    expect(split.tail).toBe("```ts\nconst a = 1;\n\nconst b = 2;\n```\n\nTail paragraph.");
  });

  it("wraps stray un-fenced XML <tool_call> blocks in xml code fences for legible history", () => {
    const raw =
      "Let me create the TODO app.\n<tool_call>\n<function=write>\n<parameter=path>\n/home/AverQel/Kinesis/todo-app.ts\n</parameter>\n<parameter=content>\n<html><body><h1>TODO</h1></body></html>\n</parameter>\n</function>\n</tool_call>";
    const normalized = normalizeMarkdown(raw);

    expect(normalized).toContain("```xml\n<tool_call>");
    expect(normalized).toContain("</tool_call>\n```");
  });
});
