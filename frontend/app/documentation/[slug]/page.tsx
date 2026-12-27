import type { Metadata } from "next";
import DocumentationRedirect from "../_components/DocumentationRedirect";
import { legacyDocumentationSlugs } from "../legacy-routes";

export const dynamicParams = false;

export function generateStaticParams() {
  return legacyDocumentationSlugs.map((slug) => ({ slug }));
}

export const metadata: Metadata = {
  title: "Documentation moved | AverQel Kinesis",
  description: "AverQel Kinesis guides are hosted on the public documentation site.",
};

export default async function LegacyDocumentationPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  return <DocumentationRedirect slug={slug} />;
}
