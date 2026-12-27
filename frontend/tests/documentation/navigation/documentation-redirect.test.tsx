import { describe, expect, it } from "vitest";

import DocumentationPage from "@/app/documentation/page";
import LegacyDocumentationPage, { generateStaticParams } from "@/app/documentation/[slug]/page";
import { legacyDocumentationSlugs } from "@/app/documentation/legacy-routes";
import DocumentationRedirect, {
  publicDocumentationUrl,
} from "@/app/documentation/_components/DocumentationRedirect";

describe("hosted documentation migration", () => {
  it("points the documentation home and legacy routes at the hosted site", () => {
    const page = DocumentationPage();
    expect(page.type).toBe(DocumentationRedirect);
    expect(publicDocumentationUrl()).toBe("https://kinesis.averqel.com/docs");
    expect(publicDocumentationUrl("deepspace-manual")).toBe(
      "https://kinesis.averqel.com/docs/deepspace-manual",
    );
  });

  it("statically preserves every old documentation route for desktop export", async () => {
    expect(generateStaticParams().map(({ slug }) => slug)).toEqual([...legacyDocumentationSlugs]);

    const page = await LegacyDocumentationPage({
      params: Promise.resolve({ slug: "deepspace-manual" }),
    });
    expect(page.props).toEqual({ slug: "deepspace-manual" });
  });
});
