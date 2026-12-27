"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  Copy,
  Check,
  Eye,
  AlertTriangle,
  Move,
  ZoomIn,
  ZoomOut,
  LocateFixed,
  Download,
  ChevronDown,
  GitBranch,
} from "lucide-react";

import {
  exportDiagramPdf,
  exportDiagramPng,
  exportDiagramSvg,
  safeExportName,
} from "@/lib/export/client-export";

import { isMermaidErrorSvg } from "../../_lib/mermaid";

import {
  COLLAPSED_BODY_MIN_HEIGHT,
  COLLAPSED_BODY_MAX_HEIGHT,
  COLLAPSED_MERMAID_MAX_HEIGHT,
  MERMAID_EXPORT_ITEM_CLASS,
  BRACKET_PALETTE,
  DEFAULT_TOKEN_STYLES,
  tokenizeCode,
  getTokenColor,
  renderHighlightedLineTokens,
  renderHighlightedCode,
  getCodeBlockVariant,
  getShellClasses,
  getCollapsedBodyHeightLimit,
  getCodeFileDescriptor,
  createObjectUrl,
  type CodeBlockProps,
  type CodeFileDescriptor,
  type CodeTokenType,
  type CodeToken,
  type CodeBlockVariant,
} from "../code-block/syntax-highlighter";
import {
  useStableId,
  useMermaidTheme,
  normalizeRenderedSvg,
  sanitizeMermaidSyntax,
} from "../code-block/mermaid-sanitizer";
export { renderHighlightedLineTokens, sanitizeMermaidSyntax };

function getMermaidFamily(source: string): string {
  const normalized = source.trim();
  const lines = normalized.split(/\r?\n/).map((line) => line.trim());
  const firstLine =
    lines.find((line) => line.length > 0 && !line.startsWith("%%"))?.toLowerCase() ?? "";
  if (firstLine.startsWith("classdiagram")) return "classdiagram";
  if (firstLine.startsWith("erdiagram")) return "erdiagram";
  if (firstLine.startsWith("statediagram")) return "statediagram";
  if (firstLine.startsWith("sequencediagram")) return "sequencediagram";
  if (firstLine.startsWith("timeline")) return "timeline";
  if (firstLine.startsWith("gantt")) return "gantt";
  if (firstLine.startsWith("journey")) return "journey";
  if (firstLine.startsWith("mindmap")) return "mindmap";
  if (firstLine.startsWith("pie")) return "pie";
  if (firstLine.startsWith("gitgraph")) return "gitgraph";
  if (firstLine.startsWith("quadrantchart")) return "quadrantchart";
  if (firstLine.startsWith("requirementdiagram")) return "requirementdiagram";
  if (firstLine.startsWith("block-beta")) return "block-beta";
  if (firstLine.startsWith("xychart-beta")) return "xychart-beta";
  if (
    firstLine.startsWith("c4context") ||
    firstLine.startsWith("c4container") ||
    firstLine.startsWith("c4component") ||
    firstLine.startsWith("c4dynamic") ||
    firstLine.startsWith("c4deployment")
  ) {
    return "c4";
  }
  if (firstLine.startsWith("architecture-beta")) return "architecture-beta";
  if (firstLine.startsWith("sankey")) return "sankey";
  if (firstLine.startsWith("packet")) return "packet";
  if (firstLine.startsWith("kanban")) return "kanban";
  if (firstLine.startsWith("zenuml")) return "zenuml";
  if (firstLine.startsWith("flowchart")) return "flowchart";
  if (firstLine.startsWith("graph")) return "graph";
  if (
    normalized.includes("->>") ||
    normalized.includes("-->>") ||
    normalized.includes("participant ")
  ) {
    return "sequencediagram";
  }
  if (normalized.includes("[*] -->") || /\bstate\s+[A-Za-z_]/i.test(normalized)) {
    return "statediagram";
  }
  if (/\b[A-Za-z0-9_-]+\s*(-->|==>|-.->|===>)\s*[A-Za-z0-9_-]+/.test(normalized)) {
    return "flowchart";
  }
  return "generic";
}

function getMermaidMinimumHeight(source: string): number {
  switch (getMermaidFamily(source)) {
    case "classdiagram":
      return 900;
    case "erdiagram":
      return 860;
    case "timeline":
      return 700;
    case "gantt":
      return 700;
    case "journey":
      return 720;
    case "sequencediagram":
      return 640;
    case "mindmap":
      return 720;
    case "c4":
    case "architecture-beta":
      return 760;
    case "sankey":
      return 620;
    case "packet":
    case "kanban":
    case "quadrantchart":
    case "xychart-beta":
    case "zenuml":
    case "block":
      return 560;
    case "gitgraph":
      return 520;
    case "pie":
      return 500;
    case "flowchart":
    case "graph":
      return 460;
    case "statediagram":
      return 440;
    default:
      return 420;
  }
}

function measureVisibleSvgContent(svg: SVGSVGElement): {
  x: number;
  y: number;
  width: number;
  height: number;
} | null {
  const elements = Array.from(
    svg.querySelectorAll<SVGGraphicsElement>(
      "rect, polygon, path, circle, ellipse, line, polyline, text, foreignObject",
    ),
  );

  let minX = Number.POSITIVE_INFINITY;
  let minY = Number.POSITIVE_INFINITY;
  let maxX = Number.NEGATIVE_INFINITY;
  let maxY = Number.NEGATIVE_INFINITY;
  let found = false;

  for (const element of elements) {
    if (
      element instanceof SVGSVGElement ||
      element.closest("defs, marker, clipPath, mask, pattern, symbol")
    ) {
      continue;
    }

    const computed = window.getComputedStyle(element);
    if (
      computed.display === "none" ||
      computed.visibility === "hidden" ||
      Number.parseFloat(computed.opacity || "1") === 0
    ) {
      continue;
    }

    try {
      const bbox = element.getBBox();
      if (!(bbox.width > 0 || bbox.height > 0)) {
        continue;
      }

      const matrix = typeof element.getCTM === "function" ? element.getCTM() : null;
      if (matrix) {
        const corners = [
          { x: bbox.x, y: bbox.y },
          { x: bbox.x + bbox.width, y: bbox.y },
          { x: bbox.x, y: bbox.y + bbox.height },
          { x: bbox.x + bbox.width, y: bbox.y + bbox.height },
        ].map((point) => ({
          x: matrix.a * point.x + matrix.c * point.y + matrix.e,
          y: matrix.b * point.x + matrix.d * point.y + matrix.f,
        }));

        minX = Math.min(minX, ...corners.map((corner) => corner.x));
        minY = Math.min(minY, ...corners.map((corner) => corner.y));
        maxX = Math.max(maxX, ...corners.map((corner) => corner.x));
        maxY = Math.max(maxY, ...corners.map((corner) => corner.y));
      } else {
        minX = Math.min(minX, bbox.x);
        minY = Math.min(minY, bbox.y);
        maxX = Math.max(maxX, bbox.x + bbox.width);
        maxY = Math.max(maxY, bbox.y + bbox.height);
      }
      found = true;
    } catch {
      // Ignore SVG elements that cannot provide bounds yet.
    }
  }

  if (!found) {
    return null;
  }

  return {
    x: minX,
    y: minY,
    width: maxX - minX,
    height: maxY - minY,
  };
}

function hasMeaningfulSvgBounds(
  bounds: {
    x: number;
    y: number;
    width: number;
    height: number;
  } | null,
): bounds is {
  x: number;
  y: number;
  width: number;
  height: number;
} {
  return Boolean(
    bounds &&
    bounds.width > MIN_MEANINGFUL_SVG_DIMENSION &&
    bounds.height > MIN_MEANINGFUL_SVG_DIMENSION,
  );
}

function readSvgViewBoxBounds(svg: SVGSVGElement): {
  x: number;
  y: number;
  width: number;
  height: number;
} | null {
  const viewBox = svg.viewBox?.baseVal;
  if (
    !viewBox ||
    !Number.isFinite(viewBox.width) ||
    viewBox.width <= 0 ||
    !Number.isFinite(viewBox.height) ||
    viewBox.height <= 0
  ) {
    return null;
  }

  return {
    x: viewBox.x,
    y: viewBox.y,
    width: viewBox.width,
    height: viewBox.height,
  };
}

const MIN_MEANINGFUL_SVG_DIMENSION = 20;

export default function CodeBlock({
  language,
  value,
  incomplete = false,
  enableRichPreview = true,
  answerStreaming = false,
  defaultPreviewOpen = false,
  title = null,
  autoHeight = false,
}: CodeBlockProps) {
  const sourceLanguage = (language ?? "code").trim().toLowerCase();
  const normalizedLanguage = ["gantt", "mmd", "mermaid-gantt", "mermaid_gantt"].includes(
    sourceLanguage,
  )
    ? "mermaid"
    : sourceLanguage;
  const normalizedMermaidValue =
    normalizedLanguage === "mermaid" ? sanitizeMermaidSyntax(value) : value;
  const codeValue = normalizedLanguage === "mermaid" ? normalizedMermaidValue : value;
  const shouldInitiallyOpenPreview =
    normalizedLanguage === "mermaid" && defaultPreviewOpen && !incomplete && !answerStreaming;
  const autoOpenIdentity = `${normalizedLanguage}:${defaultPreviewOpen ? "1" : "0"}:${normalizedMermaidValue}`;
  const supportsRichPreview =
    enableRichPreview &&
    (normalizedLanguage === "mermaid" ||
      normalizedLanguage === "vega" ||
      normalizedLanguage === "vega-lite");
  const mermaidFamily =
    normalizedLanguage === "mermaid" ? getMermaidFamily(normalizedMermaidValue) : "generic";
  const blockVariant = getCodeBlockVariant(normalizedLanguage, supportsRichPreview);
  const shellClasses = getShellClasses(blockVariant);
  const codeFileDescriptor = useMemo(
    () => getCodeFileDescriptor(normalizedLanguage, mermaidFamily),
    [mermaidFamily, normalizedLanguage],
  );

  const [copied, setCopied] = useState(false);
  // FIX: Separate copy error state so failed clipboard writes show feedback.
  const [copyError, setCopyError] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exportingDiagram, setExportingDiagram] = useState<"png" | "pdf" | null>(null);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [renderedSvg, setRenderedSvg] = useState<string | null>(null);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [isExpanded, setIsExpanded] = useState(() => shouldInitiallyOpenPreview);
  const [hasAutoOpened, setHasAutoOpened] = useState(() => shouldInitiallyOpenPreview);
  const [isRendering, setIsRendering] = useState(false);
  const [panEnabled, setPanEnabled] = useState(false);
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [bodyHeight, setBodyHeight] = useState(420);
  const mountedRef = useRef(true);
  const codeBodyRef = useRef<HTMLPreElement | null>(null);
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const svgStageRef = useRef<HTMLDivElement | null>(null);
  const scaleRef = useRef(1);
  const offsetRef = useRef({ x: 0, y: 0 });
  const autoOpenIdentityRef = useRef(autoOpenIdentity);
  const dragStateRef = useRef<{ active: boolean; x: number; y: number }>({
    active: false,
    x: 0,
    y: 0,
  });

  // FIX: Stable ID — never changes after mount.
  const diagramId = useStableId("codeblock-diagram");
  // FIX: Reactive theme — updates on dark/light mode switch.
  const mermaidTheme = useMermaidTheme();
  const usesRelaxedMermaidSecurity = [
    "c4",
    "architecture-beta",
    "sankey",
    "packet",
    "kanban",
    "block-beta",
    "timeline",
    "mindmap",
    "journey",
    "pie",
    "xychart-beta",
  ].includes(mermaidFamily);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    scaleRef.current = scale;
  }, [scale]);

  useEffect(() => {
    offsetRef.current = offset;
  }, [offset]);

  useEffect(() => {
    if (!isExpanded) {
      dragStateRef.current.active = false;
      queueMicrotask(() => {
        setPanEnabled(false);
        setScale(1);
        setOffset({ x: 0, y: 0 });
      });
    }
  }, [isExpanded]);

  useEffect(() => {
    if (autoOpenIdentityRef.current === autoOpenIdentity) {
      return;
    }

    autoOpenIdentityRef.current = autoOpenIdentity;
    setHasAutoOpened(false);
  }, [autoOpenIdentity]);

  useEffect(() => {
    if (answerStreaming && isExpanded && normalizedLanguage !== "mermaid") {
      queueMicrotask(() => setIsExpanded(false));
    }
  }, [answerStreaming, isExpanded, normalizedLanguage]);

  useEffect(() => {
    if (
      defaultPreviewOpen &&
      normalizedLanguage === "mermaid" &&
      !incomplete &&
      !answerStreaming &&
      !isExpanded &&
      !hasAutoOpened
    ) {
      queueMicrotask(() => {
        setIsExpanded(true);
        setHasAutoOpened(true);
      });
    }
  }, [
    answerStreaming,
    defaultPreviewOpen,
    hasAutoOpened,
    incomplete,
    isExpanded,
    normalizedLanguage,
  ]);

  useEffect(() => {
    if (isExpanded || autoHeight) {
      return;
    }

    const element = codeBodyRef.current;
    if (!element) {
      return;
    }

    const updateHeight = () => {
      const minimumHeight =
        normalizedLanguage === "mermaid"
          ? getMermaidMinimumHeight(normalizedMermaidValue)
          : COLLAPSED_BODY_MIN_HEIGHT;
      const maximumHeight = getCollapsedBodyHeightLimit(normalizedLanguage);
      setBodyHeight(
        Math.min(maximumHeight, Math.max(minimumHeight, Math.ceil(element.scrollHeight))),
      );
    };

    updateHeight();

    if (typeof ResizeObserver === "undefined") {
      return;
    }

    const observer = new ResizeObserver(() => {
      updateHeight();
    });
    observer.observe(element);

    return () => observer.disconnect();
  }, [autoHeight, isExpanded, normalizedMermaidValue, normalizedLanguage]);

  const clampScale = (nextScale: number) => Math.min(4.5, Math.max(0.25, nextScale));

  const getSvgBounds = () => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg) {
      return null;
    }

    if (svg.dataset.averqelViewportNormalized === "true") {
      const normalizedViewBoxBounds = readSvgViewBoxBounds(svg);
      if (normalizedViewBoxBounds) {
        return normalizedViewBoxBounds;
      }
    }

    const measuredBounds = measureVisibleSvgContent(svg);
    if (measuredBounds) {
      return measuredBounds;
    }

    const viewBoxBounds = readSvgViewBoxBounds(svg);
    if (viewBoxBounds) {
      return viewBoxBounds;
    }

    let bbox: {
      x: number;
      y: number;
      width: number;
      height: number;
    } | null = null;
    try {
      const nextBbox = typeof svg.getBBox === "function" ? svg.getBBox() : null;
      if (
        nextBbox &&
        Number.isFinite(nextBbox.width) &&
        nextBbox.width > 0 &&
        Number.isFinite(nextBbox.height) &&
        nextBbox.height > 0
      ) {
        bbox = {
          x: nextBbox.x,
          y: nextBbox.y,
          width: nextBbox.width,
          height: nextBbox.height,
        };
      }
    } catch {
      // Ignore SVGs that cannot provide a bbox yet and fall back to the viewBox.
    }

    return bbox;
  };

  const getVisibleSvgBounds = () => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg) {
      return null;
    }

    return measureVisibleSvgContent(svg);
  };

  const normalizeSvgViewport = (
    preferredBounds?: {
      x: number;
      y: number;
      width: number;
      height: number;
    } | null,
  ) => {
    const stage = svgStageRef.current;
    const svg = stage?.querySelector("svg");
    if (!stage || !svg || typeof svg.getBBox !== "function") {
      return null;
    }

    try {
      const bbox = preferredBounds ?? measureVisibleSvgContent(svg) ?? svg.getBBox();
      if (!(bbox.width > 0 && bbox.height > 0)) {
        return null;
      }

      const padding = 28;
      const width = Math.ceil(bbox.width + padding * 2);
      const height = Math.ceil(bbox.height + padding * 2);
      svg.setAttribute(
        "viewBox",
        `${Math.floor(bbox.x - padding)} ${Math.floor(bbox.y - padding)} ${width} ${height}`,
      );
      svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
      svg.setAttribute("width", `${width}`);
      svg.setAttribute("height", `${height}`);
      svg.setAttribute("overflow", "visible");
      svg.dataset.averqelViewportNormalized = "true";
      return {
        x: 0,
        y: 0,
        width,
        height,
      };
    } catch {
      // Ignore Mermaid SVGs that are not ready for bbox reads yet.
      return null;
    }
  };

  const computeCenteredOffset = useCallback(
    (
      nextScale: number,
      boundsOverride?: {
        x: number;
        y: number;
        width: number;
        height: number;
      } | null,
    ) => {
      const viewport = viewportRef.current;
      const bounds = boundsOverride ?? getSvgBounds();
      if (!viewport || !bounds) {
        return null;
      }

      return {
        x: (viewport.clientWidth - bounds.width * nextScale) / 2 - bounds.x * nextScale,
        y: (viewport.clientHeight - bounds.height * nextScale) / 2 - bounds.y * nextScale,
      };
    },
    [],
  );

  const centerDiagram = (nextScale: number) => {
    const centeredOffset = computeCenteredOffset(nextScale);
    setScale(nextScale);
    setOffset(centeredOffset ?? { x: 0, y: 0 });
  };

  const fitDiagram = useCallback(
    (
      boundsOverride?: {
        x: number;
        y: number;
        width: number;
        height: number;
      } | null,
    ) => {
      const viewport = viewportRef.current;
      const bounds = boundsOverride ?? getSvgBounds();
      if (!viewport || !bounds) {
        return;
      }

      const padding =
        mermaidFamily === "timeline" || mermaidFamily === "gantt" || mermaidFamily === "journey"
          ? 32
          : mermaidFamily === "classdiagram" || mermaidFamily === "erdiagram"
            ? 16
            : 56;
      let fitScale = clampScale(
        Math.min(
          (viewport.clientWidth - padding) / bounds.width,
          (viewport.clientHeight - padding) / bounds.height,
        ),
      );

      const minimumFitScale =
        mermaidFamily === "classdiagram" || mermaidFamily === "erdiagram"
          ? 0.9
          : mermaidFamily === "timeline" ||
              mermaidFamily === "journey" ||
              mermaidFamily === "gantt" ||
              mermaidFamily === "mindmap"
            ? 0.85
            : mermaidFamily === "flowchart" ||
                mermaidFamily === "graph" ||
                mermaidFamily === "statediagram"
              ? 0.7
              : 0.6;
      fitScale = clampScale(Math.max(minimumFitScale, fitScale));

      setScale(fitScale);
      setOffset(computeCenteredOffset(fitScale, bounds) ?? { x: 0, y: 0 });
    },
    [computeCenteredOffset, mermaidFamily],
  );

  const zoomAtViewportCenter = (multiplier: number) => {
    const viewport = viewportRef.current;
    const currentScale = scaleRef.current;
    const nextScale = clampScale(currentScale * multiplier);
    if (nextScale === currentScale || !viewport) {
      return;
    }

    const centerX = viewport.clientWidth / 2;
    const centerY = viewport.clientHeight / 2;
    const nextOffset = {
      x: centerX - ((centerX - offsetRef.current.x) / currentScale) * nextScale,
      y: centerY - ((centerY - offsetRef.current.y) / currentScale) * nextScale,
    };
    setScale(nextScale);
    setOffset(nextOffset);
  };

  useEffect(() => {
    if (!isExpanded || !renderedSvg || isRendering) {
      return;
    }

    let frame = 0;
    let cancelled = false;
    let rafId = 0;

    queueMicrotask(() => {
      setScale(1);
      setOffset({ x: 0, y: 0 });
    });

    const attemptFit = () => {
      if (cancelled) {
        return;
      }

      const viewport = viewportRef.current;
      const visibleBounds = getVisibleSvgBounds();
      if (
        viewport &&
        viewport.clientWidth > 0 &&
        viewport.clientHeight > 0 &&
        hasMeaningfulSvgBounds(visibleBounds)
      ) {
        const normalizedBounds = normalizeSvgViewport(visibleBounds);
        fitDiagram(normalizedBounds ?? visibleBounds);
        return;
      }

      if (frame < 20) {
        frame += 1;
        rafId = window.requestAnimationFrame(attemptFit);
        return;
      }

      const normalizedBounds = normalizeSvgViewport();
      const fallbackBounds = getSvgBounds();
      if (viewport && viewport.clientWidth > 0 && viewport.clientHeight > 0 && fallbackBounds) {
        fitDiagram(normalizedBounds ?? fallbackBounds);
      }
    };

    rafId = window.requestAnimationFrame(attemptFit);

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(rafId);
    };
  }, [fitDiagram, isExpanded, renderedSvg, isRendering]);

  // FIX: handleCopy now catches clipboard permission errors and shows feedback.
  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeValue);
      setCopied(true);
      setCopyError(false);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopyError(true);
      window.setTimeout(() => setCopyError(false), 2000);
    }
  };

  const handleSave = () => {
    if (!codeValue.trim()) {
      return;
    }

    const objectUrl = createObjectUrl(codeValue, codeFileDescriptor.mimeType);
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = `${codeFileDescriptor.baseName}.${codeFileDescriptor.extension}`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  };

  const handleDiagramExport = async (format: "svg" | "png" | "pdf") => {
    if (!renderedSvg) return;
    const filename = `${safeExportName(title ?? codeFileDescriptor.baseName, "diagram")}.${format}`;
    setExportError(null);
    try {
      if (format === "svg") {
        exportDiagramSvg(renderedSvg, filename);
        return;
      }
      setExportingDiagram(format);
      if (format === "png") await exportDiagramPng(renderedSvg, filename);
      else await exportDiagramPdf(renderedSvg, filename);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Diagram export failed safely.");
      setCopyError(true);
      window.setTimeout(() => setCopyError(false), 2000);
    } finally {
      setExportingDiagram(null);
    }
  };

  useEffect(() => {
    let cancelled = false;

    async function renderRichPreview() {
      if (!supportsRichPreview) {
        setRenderedSvg(null);
        setRenderError(null);
        setIsRendering(false);
        return;
      }

      if (!isExpanded) {
        setIsRendering(false);
        return;
      }

      // Vega and Mermaid render only on demand once the user opens the preview.
      if (incomplete) {
        setRenderedSvg(null);
        setRenderError(null);
        setIsRendering(false);
        return;
      }

      try {
        if (!cancelled && mountedRef.current) {
          setIsRendering(true);
        }
        if (normalizedLanguage === "mermaid") {
          const mermaidSource = normalizedMermaidValue;
          const mermaidModule = await import("mermaid");
          const mermaid = mermaidModule.default;
          const isDark = mermaidTheme === "dark";
          const isClassDiagram = mermaidFamily === "classdiagram";
          const mermaidThemeVariables: Record<string, unknown> = {
            primaryColor: isDark ? "#e0f2fe" : "#d1fae5",
            primaryTextColor: "#0f172a",
            primaryBorderColor: isDark ? "#60a5fa" : "#0f766e",
            secondaryColor: isDark ? "#dcfce7" : "#dcfce7",
            secondaryTextColor: "#0f172a",
            tertiaryColor: isDark ? "#fef3c7" : "#fef3c7",
            tertiaryTextColor: "#0f172a",
            nodeTextColor: "#0f172a",
            lineColor: isDark ? "#94a3b8" : "#475569",
            textColor: isDark ? "#e2e8f0" : "#0f172a",
            mainBkg: isDark ? "#020817" : "#ffffff",
            clusterBkg: isDark ? "#0f172a" : "#ecfdf5",
            clusterBorder: isDark ? "#334155" : "#6ee7b7",
            edgeLabelBackground: "transparent",
            actorTextColor: "#f8fafc",
            actorBorder: isDark ? "#cbd5e1" : "#334155",
          };

          if (!isClassDiagram) {
            mermaidThemeVariables.fontSize =
              mermaidFamily === "erdiagram"
                ? "14px"
                : mermaidFamily === "timeline" || mermaidFamily === "gantt"
                  ? "17px"
                  : "16px";
          }

          // FIX: Removed @ts-ignore — typed cast instead of broad suppression.
          (mermaid.initialize as (config: Record<string, unknown>) => void)({
            startOnLoad: false,
            securityLevel: usesRelaxedMermaidSecurity ? "loose" : "strict",
            suppressErrorRendering: true,
            theme: mermaidTheme,
            fontFamily: isClassDiagram
              ? undefined
              : '"IBM Plex Sans", "Segoe UI", ui-sans-serif, system-ui, -apple-system, sans-serif',
            flowchart: {
              useMaxWidth: false,
              htmlLabels: false,
              nodeSpacing: 42,
              rankSpacing: 54,
              curve: "basis",
            },
            sequence: { useMaxWidth: false, showSequenceNumbers: true },
            gantt: { useMaxWidth: false },
            themeVariables: mermaidThemeVariables,
          });

          try {
            const parsed = await mermaid.parse(mermaidSource, { suppressErrors: true });
            if (!parsed) {
              if (!cancelled && mountedRef.current) {
                setRenderError("Invalid Mermaid syntax.");
                setIsRendering(false);
              }
              return;
            }
          } catch (error) {
            if (!cancelled && mountedRef.current) {
              setRenderError(error instanceof Error ? error.message : "Invalid Mermaid syntax.");
              setIsRendering(false);
            }
            return;
          }

          // FIX: Uses stable diagramId — no new ID per render, no cache misses,
          // no orphaned SVG elements left in the DOM.
          const { svg } = await mermaid.render(diagramId, mermaidSource);

          if (isMermaidErrorSvg(svg)) {
            if (!cancelled && mountedRef.current) {
              setRenderedSvg(null);
              setRenderError("Mermaid could not render this diagram. Showing the source instead.");
              setIsRendering(false);
            }
            return;
          }

          if (!cancelled && mountedRef.current) {
            setRenderedSvg(normalizeRenderedSvg(svg, mermaidFamily));
            setRenderError(null);
            setIsRendering(false);
          }
          return;
        }

        // Vega / Vega-Lite
        const [{ parse, View }, vegaLiteModule] = await Promise.all([
          import("vega"),
          normalizedLanguage === "vega-lite" ? import("vega-lite") : Promise.resolve(null),
        ]);

        const parsedSpec = JSON.parse(value) as Record<string, unknown>;
        const vegaLiteCompiler = vegaLiteModule as unknown as {
          compile: (spec: Record<string, unknown>) => {
            spec: Record<string, unknown>;
          };
        } | null;

        const compiled =
          normalizedLanguage === "vega-lite" && vegaLiteCompiler
            ? vegaLiteCompiler.compile(parsedSpec).spec
            : parsedSpec;

        const view = new View(parse(compiled), { renderer: "none" });
        const svg = await view.toSVG();

        if (!cancelled && mountedRef.current) {
          setRenderedSvg(svg);
          setRenderError(null);
          setIsRendering(false);
        }
      } catch (error) {
        if (!cancelled && mountedRef.current) {
          setRenderedSvg(null);
          setRenderError(error instanceof Error ? error.message : "Unable to render preview.");
          setIsRendering(false);
        }
      }
    }

    void renderRichPreview();

    return () => {
      cancelled = true;
    };
  }, [
    incomplete,
    isExpanded,
    normalizedLanguage,
    supportsRichPreview,
    normalizedMermaidValue,
    mermaidTheme,
    diagramId,
    mermaidFamily,
    value,
    usesRelaxedMermaidSecurity,
  ]);

  return (
    <div
      className={
        autoHeight
          ? "group my-3 overflow-hidden rounded-xl border border-teal-700/20 bg-gradient-to-b from-slate-50 to-teal-50/40 dark:border-white/10 dark:bg-[#0d1117] dark:bg-none"
          : `${shellClasses.shell} group`
      }
    >
      <div
        className={
          autoHeight
            ? "flex h-8 items-center justify-between gap-2 border-b border-teal-700/15 bg-teal-50/80 px-3 dark:border-white/[0.08] dark:bg-[#161b22]"
            : shellClasses.header
        }
      >
        <div className="flex min-w-0 items-center gap-2">
          <span
            className={
              autoHeight
                ? "font-mono text-[11px] font-semibold text-teal-800 lowercase dark:font-medium dark:text-slate-400"
                : shellClasses.label
            }
          >
            {normalizedLanguage === "mermaid" ? "DIAGRAM" : language || "code"}
          </span>
          {title ? (
            <>
              <div className="h-3 w-[1px] bg-white/10" />
              <h4 className="truncate text-[13px] font-semibold tracking-tight text-white/90">
                {title}
              </h4>
            </>
          ) : null}
        </div>
        <div
          className={`flex items-center gap-2 ${
            normalizedLanguage === "mermaid"
              ? "opacity-0 transition group-focus-within:opacity-100 group-hover:opacity-100"
              : ""
          }`}
        >
          {supportsRichPreview && isExpanded && !answerStreaming && renderedSvg && !isRendering ? (
            <div className="flex items-center gap-1 rounded-full border border-white/10 bg-slate-900/90 p-0.5">
              <button
                type="button"
                onClick={() => setPanEnabled((current) => !current)}
                className={`rounded-full px-2 py-1.5 transition ${
                  panEnabled
                    ? "bg-primary/25 text-primary"
                    : "text-white/70 hover:bg-white/5 hover:text-white"
                }`}
                title="Toggle pan"
              >
                <Move size={14} />
              </button>
              <button
                type="button"
                onClick={() => zoomAtViewportCenter(1.2)}
                className="rounded-full px-2 py-1.5 text-white/70 transition hover:bg-white/5 hover:text-white"
                title="Zoom in"
              >
                <ZoomIn size={14} />
              </button>
              <button
                type="button"
                onClick={() => zoomAtViewportCenter(1 / 1.2)}
                className="rounded-full px-2 py-1.5 text-white/70 transition hover:bg-white/5 hover:text-white"
                title="Zoom out"
              >
                <ZoomOut size={14} />
              </button>
              <button
                type="button"
                onClick={() => fitDiagram()}
                className="rounded-full px-3 py-1.5 text-[11px] font-semibold text-white/70 transition hover:bg-white/5 hover:text-white"
                title="Fit diagram"
              >
                Fit
              </button>
              <button
                type="button"
                onClick={() => centerDiagram(scaleRef.current)}
                className="rounded-full px-2 py-1.5 text-white/70 transition hover:bg-white/5 hover:text-white"
                title="Center diagram"
              >
                <LocateFixed size={14} />
              </button>
            </div>
          ) : null}
          {normalizedLanguage === "mermaid" ? (
            <div className="relative">
              <button
                type="button"
                onClick={() => setExportMenuOpen((current) => !current)}
                className={shellClasses.button}
                aria-label="Export Mermaid diagram"
                aria-expanded={exportMenuOpen}
              >
                <Download size={13} />
                <span className="hidden sm:inline">Export</span>
                <ChevronDown size={13} />
              </button>
              {exportMenuOpen ? (
                <div className="theme-panel-strong border-border bg-card text-foreground absolute top-9 right-0 z-50 grid min-w-36 gap-1 rounded-lg border p-1 shadow-xl">
                  <button type="button" onClick={handleSave} className={MERMAID_EXPORT_ITEM_CLASS}>
                    Mermaid (.mmd)
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("svg")}
                    disabled={!renderedSvg || isRendering}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    SVG
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("png")}
                    disabled={!renderedSvg || isRendering || exportingDiagram !== null}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    {exportingDiagram === "png" ? "PNG…" : "PNG"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiagramExport("pdf")}
                    disabled={!renderedSvg || isRendering || exportingDiagram !== null}
                    className={MERMAID_EXPORT_ITEM_CLASS}
                  >
                    {exportingDiagram === "pdf" ? "PDF…" : "PDF"}
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <button
              type="button"
              onClick={handleSave}
              disabled={!codeValue.trim()}
              className={
                autoHeight
                  ? "inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-slate-600 transition hover:bg-teal-500/10 hover:text-slate-950 disabled:cursor-not-allowed disabled:opacity-40 dark:text-slate-400 dark:hover:bg-white/[0.08] dark:hover:text-slate-100"
                  : shellClasses.button
              }
              title={`Export as .${codeFileDescriptor.extension}`}
            >
              <Download size={12} />
              <span className="hidden sm:inline">
                {autoHeight
                  ? `.${codeFileDescriptor.extension}`
                  : `Export .${codeFileDescriptor.extension}`}
              </span>
            </button>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className={
              autoHeight
                ? "inline-flex cursor-pointer items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-slate-600 transition hover:bg-teal-500/10 hover:text-slate-950 dark:text-slate-400 dark:hover:bg-white/[0.08] dark:hover:text-slate-100"
                : shellClasses.button
            }
          >
            {copied ? (
              <Check size={12} className="text-emerald-400" />
            ) : copyError ? (
              <AlertTriangle size={12} className="text-amber-500" />
            ) : (
              <Copy size={12} />
            )}
            <span className="hidden sm:inline">
              {copied ? "Copied" : copyError ? "Failed" : "Copy"}
            </span>
          </button>
          {supportsRichPreview ? (
            <button
              type="button"
              onClick={() => setIsExpanded((current) => !current)}
              disabled={incomplete || answerStreaming || !value.trim()}
              className={`${shellClasses.button} ${isExpanded ? "border-primary/20 bg-primary/10 text-primary" : ""}`}
              title="View diagram"
              aria-label={isExpanded ? "Hide View" : "View"}
            >
              <Eye size={13} />
              <span>{isExpanded ? "Hide View" : "View"}</span>
            </button>
          ) : null}
        </div>
      </div>
      {supportsRichPreview && isExpanded && !answerStreaming ? (
        isRendering || incomplete ? (
          <div className="px-4 py-4">
            <div className="border-primary/15 bg-primary/5 rounded-[1.5rem] border p-6 backdrop-blur-sm">
              <div className="flex items-center gap-4">
                <div className="bg-primary/10 text-primary border-primary/20 flex h-10 w-10 items-center justify-center rounded-2xl border">
                  <GitBranch size={20} />
                </div>
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="text-primary/90 text-sm font-semibold tracking-tight">
                      Processing Repository
                    </span>
                    <span className="bg-primary h-1.5 w-1.5 animate-ping rounded-full" />
                  </div>
                  <div className="text-primary/40 text-[11px] font-medium tracking-wide uppercase">
                    Analyzing Git Topology
                  </div>
                </div>
              </div>
              <div className="mt-5 space-y-2">
                <div className="bg-primary/5 h-2 w-full animate-pulse rounded-full" />
                <div className="bg-primary/5 h-2 w-3/4 animate-pulse rounded-full" />
                <div className="bg-primary/5 h-2 w-5/6 animate-pulse rounded-full" />
              </div>
            </div>
          </div>
        ) : renderedSvg ? (
          <div
            ref={viewportRef}
            data-testid="diagram-stage"
            className={`relative overflow-hidden bg-slate-950/70 ${
              panEnabled ? "cursor-grab active:cursor-grabbing" : "cursor-default"
            }`}
            style={{ height: bodyHeight }}
            onPointerDown={(event) => {
              if (!panEnabled) {
                return;
              }
              dragStateRef.current = { active: true, x: event.clientX, y: event.clientY };
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              if (!panEnabled || !dragStateRef.current.active) {
                return;
              }

              const deltaX = event.clientX - dragStateRef.current.x;
              const deltaY = event.clientY - dragStateRef.current.y;
              dragStateRef.current = { active: true, x: event.clientX, y: event.clientY };
              setOffset((current) => ({
                x: current.x + deltaX,
                y: current.y + deltaY,
              }));
            }}
            onPointerUp={(event) => {
              dragStateRef.current.active = false;
              if (event.currentTarget.hasPointerCapture(event.pointerId)) {
                event.currentTarget.releasePointerCapture(event.pointerId);
              }
            }}
            onPointerLeave={() => {
              dragStateRef.current.active = false;
            }}
          >
            <div className="absolute inset-0 overflow-hidden">
              <div
                ref={svgStageRef}
                data-visual-export-source={normalizedLanguage === "mermaid" ? "diagram" : undefined}
                className="absolute top-0 left-0 [&_svg]:block [&_svg]:max-w-none"
                style={{
                  transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
                  transformOrigin: "top left",
                  willChange: "transform",
                }}
                dangerouslySetInnerHTML={{ __html: renderedSvg }}
              />
            </div>
          </div>
        ) : renderError ? (
          <div className="px-4 py-4">
            <div className="rounded-[1.5rem] border border-amber-300/20 bg-amber-500/10 p-6 text-sm text-amber-100/85">
              {renderError}
            </div>
          </div>
        ) : (
          <div className="px-4 py-4">
            <div className="rounded-[1.5rem] border border-white/10 bg-white/5 p-6 text-sm text-white/70">
              Diagram render is not ready yet.
            </div>
          </div>
        )
      ) : (
        <pre
          ref={codeBodyRef}
          data-testid="highlighted-code-block"
          className={
            autoHeight
              ? "deepspace-code-scroll !m-0 overflow-auto rounded-none border-0 bg-white/80 px-3.5 py-3 text-[12.5px] leading-[1.35rem] text-slate-900 dark:bg-[#0d1117] dark:text-slate-200"
              : shellClasses.codeSurface
          }
          style={autoHeight ? { maxHeight: 540 } : { height: bodyHeight }}
        >
          <code className="relative block text-[12.5px] font-[var(--font-geist-mono,ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,Liberation_Mono,Courier_New,monospace)]">
            <span className="pointer-events-none absolute whitespace-pre-wrap opacity-0">
              {codeValue}
            </span>
            {renderHighlightedCode(codeValue, normalizedLanguage, autoHeight)}
          </code>
        </pre>
      )}

      {renderError && !(supportsRichPreview && isExpanded && !answerStreaming) ? (
        <div className="border-glass-border/20 border-t px-4 py-3 text-xs text-amber-700 dark:text-amber-200/85">
          {renderError}
        </div>
      ) : null}
      {exportError ? (
        <div
          className="border-glass-border/20 border-t px-4 py-3 text-xs text-amber-700 dark:text-amber-200/85"
          role="alert"
        >
          {exportError}
        </div>
      ) : null}
    </div>
  );
}
