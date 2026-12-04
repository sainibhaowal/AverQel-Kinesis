import { normalizeMarkdown } from "@/app/dashboard/query/_lib/markdown";

describe("answer markdown normalization", () => {
  it("unwraps a complete markdown fence", () => {
    expect(normalizeMarkdown("```markdown\n## Hello\n```")).toBe("## Hello");
  });

  it("repairs collapsed headings and separated table fences", () => {
    expect(
      normalizeMarkdown(
        "Memory Efficiency#### Key Improvement\n| Model | FLOPs |\n\n| --- | --- |",
      ),
    ).toContain("Memory Efficiency\n\n#### Key Improvement\n| Model | FLOPs |\n| --- | --- |");
  });

  it("recovers rows when a provider concatenates a whole table into one line", () => {
    const normalized = normalizeMarkdown(
      "| Non-Ideality | Impact | Mitigation | | :--- | :--- | :--- | | Clock Jitter | Noise floor | PLL | | Capacitor Mismatch | kT/C noise | Larger caps |",
    );

    expect(normalized).toContain("| Non-Ideality | Impact | Mitigation |");
    expect(normalized).toContain("| Clock Jitter | Noise floor | PLL |");
    expect(normalized).toContain("| Capacitor Mismatch | kT/C noise | Larger caps |");
    expect(normalized).not.toContain("| | :---");
  });

  it("recovers flattened rows when a two-column table has only one separator cell", () => {
    const normalized = normalizeMarkdown(
      "| Module | Role | | ------- | | Core Heartbeat | Loop + event bus | | Attention/Workspace | Focus and working context | | Memory Stack | Storage and retrieval | | Self-Model | Internal representation of the system | | Affect/Drives | Motivations and goals | | Verifier & Safety | Checks and rollback |",
    );

    expect(normalized).toContain("| Module | Role |\n| --- | --- |");
    expect(normalized).toContain("| Core Heartbeat | Loop + event bus |");
    expect(normalized).toContain("| Verifier & Safety | Checks and rollback |");
    expect(normalized).not.toContain("| | | Core Heartbeat");
  });

  it("repairs a one-cell separator in a multiline table", () => {
    const normalized = normalizeMarkdown(
      [
        "The document lists these DCN subsystems:",
        "",
        "| Module | Role |",
        "| ------- |",
        "| Core Heartbeat | Loop + event bus |",
        "| Attention/Workspace | Focus and working context |",
        "| Memory Stack | Episodic/storage memory |",
      ].join("\n"),
    );

    expect(normalized).toContain("| Module | Role |\n| --- | --- |");
    expect(normalized).toContain("| Core Heartbeat | Loop + event bus |");
    expect(normalized).toContain("| Memory Stack | Episodic/storage memory |");
  });
});
