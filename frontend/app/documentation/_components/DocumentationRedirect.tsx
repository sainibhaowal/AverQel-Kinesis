"use client";

import { useEffect } from "react";

const PUBLIC_DOCS_ORIGIN = "https://kinesis.averqel.com";

export function publicDocumentationUrl(slug = "") {
  return `${PUBLIC_DOCS_ORIGIN}${slug ? `/docs/${encodeURIComponent(slug)}` : "/docs"}`;
}

export default function DocumentationRedirect({ slug = "" }: { slug?: string }) {
  const targetUrl = publicDocumentationUrl(slug);

  useEffect(() => {
    window.location.replace(`${targetUrl}${window.location.search}${window.location.hash}`);
  }, [targetUrl]);

  return (
    <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center gap-4 px-6 py-12">
      <h1 className="text-foreground text-3xl font-bold">Documentation moved</h1>
      <p className="text-muted-foreground">
        The AverQel Kinesis guides are now hosted on the public documentation site.
      </p>
      <a className="text-primary underline" href={targetUrl}>
        Open the hosted documentation
      </a>
    </main>
  );
}
