import type { Metadata } from "next";
import DocumentationRedirect from "./_components/DocumentationRedirect";

export const metadata: Metadata = {
  title: "Documentation moved | AverQel Kinesis",
  description: "AverQel Kinesis guides are hosted on the public documentation site.",
};

export default function DocumentationPage() {
  return <DocumentationRedirect />;
}
