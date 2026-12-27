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

export function useStableId(prefix: string): string {
  const id = useId();
  return `${prefix}-${id.replace(/:/g, "")}`;
}

// FIX: Reactive dark mode — watches documentElement class changes via
// MutationObserver so theme switches after mount trigger a re-render.
// The old code read the class once at effect time and never updated.
export function useMermaidTheme(): "dark" | "default" {
  const [theme, setTheme] = useState<"dark" | "default">(() => {
    if (typeof document === "undefined") return "default";
    return document.documentElement.classList.contains("dark") ? "dark" : "default";
  });

  useEffect(() => {
    if (typeof document === "undefined") return;

    const observer = new MutationObserver(() => {
      const isDark = document.documentElement.classList.contains("dark");
      setTheme(isDark ? "dark" : "default");
    });

    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });

    return () => observer.disconnect();
  }, []);

  return theme;
}

export function normalizeRenderedSvg(svg: string, mermaidFamily?: string): string {
  if (!svg.trim()) {
    return svg;
  }

  const classDiagramContrastStyle = `
<style>
svg {
  background: transparent !important;
}
.classBox,
.divider,
.classGroup line,
.classGroup path,
.relation line,
.relation path {
  stroke: #cbd5e1 !important;
}
.classTitle,
.classTitle text,
.classTitle tspan,
.classText,
.classText text,
.classText tspan,
.relation text,
.relation tspan,
.label text,
.label span,
.edgeLabel text {
  fill: #f8fafc !important;
  color: #f8fafc !important;
  opacity: 1 !important;
}
</style>`;

  const contrastStyle = `
<style>
svg {
  background: transparent !important;
}
.node rect,
.node polygon,
.node path,
.node circle,
.node ellipse,
.cluster rect,
.classBox,
.entityBox,
.attributeBoxOdd,
.attributeBoxEven,
.stateGroup rect,
.stateGroup path,
.task,
.section-root rect,
.loopLine,
.note,
.timeline-node,
.section-rect,
.mindmap-node rect,
.mindmap-node circle,
.mindmap-node path,
.mindmap-node polygon {
  stroke: #cbd5e1 !important;
  stroke-width: 1.6px !important;
}
.edgePath path,
.flowchart-link,
.relationshipLine,
.messageLine0,
.messageLine1,
.dependencyLine,
.transition,
.actor-line,
.loopLine,
.activation0,
.activation1,
.activation2,
.timeline-line,
.timeline-connector,
.mindmap-edge,
.mindmap-edge-connector,
path[marker-end],
path[marker-start] {
  stroke: #cbd5e1 !important;
  stroke-width: 1.7px !important;
}
.marker,
.marker path,
.arrowheadPath,
marker path {
  fill: #cbd5e1 !important;
  stroke: #cbd5e1 !important;
}
.label text,
.cluster-label text,
.nodeLabel,
.classLabel .label,
.entityLabel,
.messageText,
.noteText,
.actor,
.actor text,
.section-root text,
.state-title,
.state-title text,
.taskText,
.label span,
.label p,
.label foreignObject div,
.label foreignObject span,
.timeline-event-text,
.event-text,
.section-text,
.marker-text,
.mindmap-node text,
.mindmap-node tspan,
.mindmap-label,
.nodeLabel {
  fill: #f8fafc !important;
  color: #f8fafc !important;
  opacity: 1 !important;
}
.edgeLabel text,
.edgeLabel span,
.edgeLabel div {
  fill: #f8fafc !important;
  color: #f8fafc !important;
  background: transparent !important;
  opacity: 1 !important;
}
.label-container,
.edgeLabel,
.edgeLabel rect,
.edgeLabel foreignObject {
  background: transparent !important;
  fill: transparent !important;
}
.classTitle,
.classText,
.classText text,
.classText tspan,
.classTitle text,
.classTitle tspan,
.relation text,
.relation tspan,
.labelText,
.nodeLabel tspan,
.messageText tspan,
.edgeTerminals,
.edgeTerminals text,
.attributeBoxOdd text,
.attributeBoxEven text,
.entityBox text,
.section-root text,
.timeline-event-text tspan,
.mindmap-node text,
.mindmap-node tspan,
.mindmap-label,
.nodeLabel,
.zen-participant text,
.zen-message text,
.zen-note text,
.zen-fragment text {
  fill: #f8fafc !important;
  color: #f8fafc !important;
  opacity: 1 !important;
}
.divider,
.classGroup line,
.classGroup path,
.relation line,
.relation path {
  stroke: #cbd5e1 !important;
  stroke-width: 1.6px !important;
}
.node rect,
.node polygon,
.node circle,
.node ellipse,
.label-container {
  filter: none !important;
}
</style>`;

  const style = [
    "width:auto !important",
    "max-width:none !important",
    "min-width:0",
    "height:auto !important",
    "max-height:none !important",
    "display:block",
    "overflow:visible",
  ].join(";");

  const styleBlock = mermaidFamily === "classdiagram" ? classDiagramContrastStyle : contrastStyle;
  const withContrast = /<svg\b[^>]*>/i.test(svg)
    ? svg.replace(/<svg\b([^>]*)>/i, `<svg$1>${styleBlock}`)
    : svg;

  if (/<svg\b[^>]*style=/i.test(withContrast)) {
    return withContrast.replace(
      /<svg\b([^>]*?)style=(["'])(.*?)\2([^>]*)>/i,
      (_m, before, quote, existing, after) => {
        const merged = `${existing};${style}`;
        return `<svg${before}style=${quote}${merged}${quote}${after}>`;
      },
    );
  }

  return withContrast.replace(/<svg\b([^>]*)>/i, `<svg$1 style="${style}">`);
}

export function sanitizeMermaidSyntax(source: string): string {
  const normalized = source.trim();
  if (!normalized) {
    return source;
  }

  const simplifyTextualMermaidLabel = (value: string): string => {
    const normalizedValue = value.trim();
    if (!normalizedValue) {
      return value;
    }
    return normalizedValue
      .replaceAll("&", " and ")
      .replaceAll(":", " ")
      .replaceAll(";", " ")
      .replaceAll(",", " ")
      .replaceAll("(", " ")
      .replaceAll(")", " ")
      .replaceAll('"', "")
      .replaceAll("'", "")
      .replace(/[^\w\s/\-]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  };

  const sanitizeMindmapLine = (line: string): string => {
    const leading = line.match(/^\s*/)?.[0] ?? "";
    const content = line.slice(leading.length).trimEnd();
    if (!content || content.startsWith("%%") || content.startsWith("::")) {
      return line;
    }

    const wrapped = content.match(
      /^([A-Za-z_][\w-]*)(\(\(|\(\[|\[\[|\(|\[)(.*?)(\)\)|\]\)|\]\]|\)|\])$/,
    );
    if (wrapped) {
      const [, nodeId, openWrap, label, closeWrap] = wrapped;
      return `${leading}${nodeId}${openWrap}${simplifyTextualMermaidLabel(label)}${closeWrap}`;
    }

    return `${leading}${simplifyTextualMermaidLabel(content)}`;
  };

  const repairMindmapStructure = (lines: string[]): string[] => {
    const body = lines.slice(1);
    const contentLines = body.filter((line) => {
      const trimmed = line.trim();
      return Boolean(trimmed) && !trimmed.startsWith("%%");
    });

    if (contentLines.length === 0) {
      return lines;
    }

    const hasExplicitRoot = contentLines.some((line) => line.trim().startsWith("root"));
    if (hasExplicitRoot) {
      return lines;
    }

    const firstContent = contentLines[0]?.trim() ?? "Root";
    const normalizedRootLabel = simplifyTextualMermaidLabel(
      firstContent.replace(/^[-*]\s*/, "").replace(/^#+\s*/, ""),
    );

    const repaired = [lines[0] ?? "mindmap", `  root((${normalizedRootLabel || "Root"}))`];
    let rootAssigned = false;

    for (const originalLine of body) {
      const trimmed = originalLine.trim();
      if (!trimmed) {
        continue;
      }
      if (trimmed.startsWith("%%")) {
        repaired.push(originalLine);
        continue;
      }

      const sanitizedLine = sanitizeMindmapLine(originalLine).trim();
      if (!rootAssigned && sanitizedLine === simplifyTextualMermaidLabel(firstContent)) {
        rootAssigned = true;
        continue;
      }

      repaired.push(`    ${sanitizedLine}`);
    }

    return repaired;
  };

  const sanitizeJourneyLine = (line: string): string => {
    const inferJourneyActor = (label: string) => {
      const firstWord =
        label
          .trim()
          .split(/\s+/, 1)[0]
          ?.replace(/[^\w-]/g, "") ?? "";
      if (/^(user|admin|system|analyst|reviewer|customer|client)$/i.test(firstWord)) {
        return firstWord;
      }
      return "User";
    };

    const indent = line.match(/^\s*/)?.[0] ?? "";
    const stripped = line.trim();
    if (!stripped || stripped.startsWith("%%")) {
      return line;
    }
    if (stripped.toLowerCase().startsWith("title ")) {
      return `${indent}title ${simplifyTextualMermaidLabel(stripped.slice(6))}`;
    }
    if (stripped.toLowerCase().startsWith("section ")) {
      return `${indent}section ${simplifyTextualMermaidLabel(stripped.slice(8))}`;
    }
    const arrowMatch = stripped.match(/^(?:->|-->|[-*])\s*(.+)$/);
    if (arrowMatch) {
      const label = simplifyTextualMermaidLabel(arrowMatch[1] ?? "");
      return `${indent}${label}: 5: System`;
    }

    const parts = stripped
      .split(":")
      .map((part) => part.trim())
      .filter(Boolean);
    if (parts.length >= 2) {
      const label = simplifyTextualMermaidLabel(parts[0] ?? "");
      const score = parts[1] ?? "";
      const normalizedScore = score.match(/^\d+$/) ? score : "5";
      const actorSource =
        score.match(/^\d+$/) && parts.length > 2
          ? parts.slice(2).join(" ")
          : score.replace(/\$[^$]+\$/g, "").replace(/^[->-]+\s*/, "");
      const actor = simplifyTextualMermaidLabel(actorSource) || inferJourneyActor(label);
      return `${indent}${label}: ${normalizedScore}: ${actor}`;
    }

    const label = simplifyTextualMermaidLabel(stripped);
    return `${indent}${label}: 5: ${inferJourneyActor(label)}`;
  };

  const sanitizeTimelineLine = (line: string): string => {
    const indent = line.match(/^\s*/)?.[0] ?? "";
    const stripped = line.trim();
    if (!stripped || stripped.startsWith("%%")) {
      return line;
    }
    if (stripped.toLowerCase().startsWith("title ")) {
      return `${indent}title ${simplifyTextualMermaidLabel(stripped.slice(6))}`;
    }
    if (stripped.toLowerCase().startsWith("section ")) {
      return `${indent}section ${simplifyTextualMermaidLabel(stripped.slice(8))}`;
    }
    if (stripped.includes(":")) {
      const separatorIndex = stripped.indexOf(":");
      const left = separatorIndex >= 0 ? stripped.slice(0, separatorIndex) : stripped;
      const right = separatorIndex >= 0 ? stripped.slice(separatorIndex + 1) : "";
      return `${indent}${simplifyTextualMermaidLabel(left ?? "")} : ${simplifyTextualMermaidLabel(right ?? "")}`;
    }
    return `${indent}${simplifyTextualMermaidLabel(stripped)}`;
  };

  const sanitizeGanttLine = (line: string): string => {
    const indent = line.match(/^\s*/)?.[0] ?? "";
    const stripped = line.trim();
    const lowered = stripped.toLowerCase();
    if (!stripped || stripped.startsWith("%%")) {
      return line;
    }
    if (lowered.startsWith("title ")) {
      return `${indent}title ${simplifyTextualMermaidLabel(stripped.slice(6))}`;
    }
    if (lowered.startsWith("section ")) {
      return `${indent}section ${simplifyTextualMermaidLabel(stripped.slice(8))}`;
    }
    if (
      lowered.startsWith("dateformat ") ||
      lowered.startsWith("axisformat ") ||
      lowered.startsWith("tickinterval ") ||
      lowered.startsWith("excludes ") ||
      lowered.startsWith("todaymarker ")
    ) {
      return line;
    }
    if (stripped.includes(":")) {
      const separatorIndex = stripped.indexOf(":");
      const left = separatorIndex >= 0 ? stripped.slice(0, separatorIndex) : stripped;
      const right = separatorIndex >= 0 ? stripped.slice(separatorIndex + 1) : "";
      return `${indent}${simplifyTextualMermaidLabel(left ?? "")} :${right ?? ""}`;
    }
    return `${indent}${simplifyTextualMermaidLabel(stripped)}`;
  };

  const normalizeErCardinality = (token: string, side: "left" | "right") => {
    const normalizedToken = token
      .trim()
      .replace(/^["']|["']$/g, "")
      .toLowerCase();
    if (["1", "one", "exactly one", "||"].includes(normalizedToken)) {
      return "||";
    }
    if (["0..1", "0,1", "zero or one", "optional one", "o|", "|o", "o"].includes(normalizedToken)) {
      return side === "left" ? "o|" : "|o";
    }
    if (
      ["many", "1..*", "one or more", "mandatory many", "|{", "}|", "{"].includes(normalizedToken)
    ) {
      return side === "left" ? "}|" : "|{";
    }
    if (
      ["0..*", "0,*", "zero or more", "optional many", "o{", "}o", "*"].includes(normalizedToken)
    ) {
      return side === "left" ? "}o" : "o{";
    }
    return token.trim();
  };

  const normalizeErConnector = (token: string) => {
    const stripped = token.trim().replace(/^["']|["']$/g, "");
    if (stripped.includes("..")) {
      return "..";
    }
    return "--";
  };

  const sanitizeErRelation = (candidate: string): string | null => {
    const stripped = candidate
      .trim()
      .replace(/^\|+|\|+$/g, "")
      .trim();
    if (!stripped || !stripped.includes(":")) {
      return null;
    }

    for (const [pattern, order] of [
      [
        /^([A-Za-z_][\w]*)\s+"([^"]+)"\s+([-.o|{}]+)\s+"([^"]+)"\s+([A-Za-z_][\w]*)(\s*:\s*.*)?$/,
        ["entity", "leftCard", "connector", "rightCard", "target", "label"] as const,
      ],
      [
        /^([A-Za-z_][\w]*)\s+"([^"]+)"\s+([-.o|{}]+)\s+([A-Za-z_][\w]*)\s+"([^"]+)"(\s*:\s*.*)?$/,
        ["entity", "leftCard", "connector", "target", "rightCard", "label"] as const,
      ],
      [
        /^([A-Za-z_][\w]*)\s+([-.o|{}]+)\s+"([^"]+)"\s+([A-Za-z_][\w]*)\s+"([^"]+)"(\s*:\s*.*)?$/,
        ["entity", "connector", "leftCard", "target", "rightCard", "label"] as const,
      ],
    ] as const) {
      const match = stripped.match(pattern);
      if (!match) {
        continue;
      }
      const parts = Object.fromEntries(order.map((key, i) => [key, match[i + 1] ?? ""]));
      return `${String(parts.entity).trim()} ${normalizeErCardinality(String(parts.leftCard), "left")}${normalizeErConnector(String(parts.connector))}${normalizeErCardinality(String(parts.rightCard), "right")} ${String(parts.target).trim()}${String(parts.label ?? "")}`;
    }

    const relationMatch = stripped.match(
      /^([A-Za-z_][\w]*)\s+([|o{}.\- ]+)\s+([A-Za-z_][\w]*)\s*:\s*(.+)$/,
    );
    if (!relationMatch) {
      return null;
    }

    const [, leftEntity, relationBlobRaw, rightEntity, label] = relationMatch;
    const relationBlob = relationBlobRaw.replace(/\s+/g, "");
    const connector = relationBlob.includes("..") ? ".." : "--";
    const [leftRaw = "|", rightRaw = "|"] = relationBlob.split(connector);
    return `${leftEntity} ${normalizeErCardinality(leftRaw || "|", "left")}${connector}${normalizeErCardinality(rightRaw || "|", "right")} ${rightEntity} : ${label}`;
  };

  const normalizeClassCardinality = (token: string) => {
    const normalizedToken = token
      .trim()
      .replace(/^["']|["']$/g, "")
      .toLowerCase();
    if (["o", "0..1", "0,1", "zero or one", "optional one"].includes(normalizedToken)) {
      return "0..1";
    }
    if (["*", "many", "0..*", "0,*", "zero or more"].includes(normalizedToken)) {
      return "*";
    }
    if (["1..*", "one or more"].includes(normalizedToken)) {
      return "1..*";
    }
    if (["1", "one", "exactly one"].includes(normalizedToken)) {
      return "1";
    }
    return token.trim().replace(/^["']|["']$/g, "");
  };

  const sanitizeClassRelation = (candidate: string): string | null => {
    const stripped = candidate.trim();
    if (!stripped || !stripped.includes('"')) {
      return null;
    }

    const malformedDoubleCardMatch = stripped.match(
      /^([A-Za-z_][\w]*)\s+"([^"]+)"\s+([-.<>*o]+)\s+"([^"]+)"\s+([A-Za-z_][\w]*)\s+"([^"]+)"(\s*:\s*.*)?$/,
    );
    if (malformedDoubleCardMatch) {
      const [, leftEntity, leftCard, relation, middleCard, rightEntity, , label = ""] =
        malformedDoubleCardMatch;
      return `${leftEntity} "${normalizeClassCardinality(leftCard)}" ${relation} "${normalizeClassCardinality(middleCard)}" ${rightEntity}${label}`;
    }

    const validMatch = stripped.match(
      /^([A-Za-z_][\w]*)\s+"([^"]+)"\s+([-.<>*o]+)\s+"([^"]+)"\s+([A-Za-z_][\w]*)(\s*:\s*.*)?$/,
    );
    if (validMatch) {
      const [, leftEntity, leftCard, relation, rightCard, rightEntity, label = ""] = validMatch;
      return `${leftEntity} "${normalizeClassCardinality(leftCard)}" ${relation} "${normalizeClassCardinality(rightCard)}" ${rightEntity}${label}`;
    }

    const malformedMatch = stripped.match(
      /^([A-Za-z_][\w]*)\s+"([^"]+)"\s+([-.<>*o]+)\s+([A-Za-z_][\w]*)\s+"([^"]+)"(\s*:\s*.*)?$/,
    );
    if (malformedMatch) {
      const [, leftEntity, leftCard, relation, rightEntity, rightCard, label = ""] = malformedMatch;
      return `${leftEntity} "${normalizeClassCardinality(leftCard)}" ${relation} "${normalizeClassCardinality(rightCard)}" ${rightEntity}${label}`;
    }

    return null;
  };

  const canonicalizeClassMember = (candidate: string): string => {
    const stripped = candidate.trim();
    if (!stripped) return candidate;

    if (/^[+\-#~]?\s*[A-Za-z_]\w*\s*:\s*[\w.~<> ,\[\]]+$/.test(stripped)) {
      return stripped;
    }

    const match = stripped.match(/^([+\-#~]?)\s*([A-Za-z_][\w.<>~, \[\]]*)\s+([A-Za-z_]\w*)$/);
    if (match) {
      const [, visibility, rawType, name] = match;
      const normalizedType = rawType
        .trim()
        .replace(/</g, "~")
        .replace(/>/g, "~")
        .replace(/\s+/g, " ");
      return `${visibility}${name}: ${normalizedType}`;
    }

    return stripped;
  };

  const sanitizeClassAttribute = (candidate: string): string => {
    const stripped = candidate.trim();
    if (
      !stripped ||
      stripped.startsWith("class ") ||
      stripped.startsWith("direction ") ||
      stripped.includes('"')
    ) {
      return candidate;
    }

    if (/^[+\-#~]/.test(stripped)) {
      const canonical = canonicalizeClassMember(stripped);
      if (
        canonical === stripped &&
        /[<~]\s*[A-Z][\w.]*\s*[>~]/.test(canonical) &&
        !canonical.includes(":")
      ) {
        return "";
      }
      return canonical;
    }
    if (/[<~]\s*[A-Z][\w.]*\s*[>~]/.test(stripped)) {
      return "";
    }

    return candidate.replace(
      /<([A-Za-z_][\w., ]*)>/g,
      (_full, typeName: string) => `~${typeName.trim()}~`,
    );
  };

  const isClassDeclarationStart = (candidate: string): string | null => {
    const stripped = candidate.trim();
    const explicitMatch = stripped.match(/^class\s+([A-Za-z_][\w]*)\s*$/);
    if (explicitMatch) {
      return explicitMatch[1] ?? null;
    }

    const implicitMatch = stripped.match(/^([A-Za-z_][\w]*)\s*$/);
    if (implicitMatch) {
      return implicitMatch[1] ?? null;
    }

    return null;
  };

  const repairDetachedClassMembers = (lines: string[]): string[] => {
    const repaired: string[] = [];

    for (let index = 0; index < lines.length; index += 1) {
      const line = lines[index] ?? "";
      const className = isClassDeclarationStart(line);
      const trimmed = line.trim();

      if (
        !className ||
        trimmed.includes("{") ||
        trimmed.startsWith("direction ") ||
        trimmed.startsWith("note ") ||
        trimmed.startsWith("%%")
      ) {
        repaired.push(line);
        continue;
      }

      const members: string[] = [];
      let cursor = index + 1;

      while (cursor < lines.length) {
        const candidate = lines[cursor] ?? "";
        const candidateTrimmed = candidate.trim();

        if (!candidateTrimmed) {
          cursor += 1;
          continue;
        }

        if (
          isClassDeclarationStart(candidate) ||
          candidateTrimmed.startsWith("direction ") ||
          candidateTrimmed.startsWith("note ") ||
          candidateTrimmed.startsWith("%%") ||
          candidateTrimmed.startsWith("class ") ||
          candidateTrimmed.includes("{") ||
          candidateTrimmed.includes("}") ||
          sanitizeClassRelation(candidateTrimmed)
        ) {
          break;
        }

        if (/^[+\-#~]/.test(candidateTrimmed)) {
          const sanitizedMember = sanitizeClassAttribute(candidateTrimmed).trim();
          if (sanitizedMember) {
            members.push(`  ${sanitizedMember}`);
          }
          cursor += 1;
          continue;
        }

        break;
      }

      if (members.length > 0) {
        repaired.push(`class ${className} {`);
        repaired.push(...members);
        repaired.push("}");
        index = cursor - 1;
        continue;
      }

      repaired.push(line);
    }

    return repaired;
  };

  // 1. Syntax Self-Healing: Fix common LLM grammar errors before any other processing
  let healed = normalized;

  // Strip hallucinated internal markdown fences often generated by LLMs
  healed = healed.replace(/^\s*```[a-zA-Z-]*\s*$/gm, "");

  // Fix generic flowcharts missing diagram declaration
  const firstLineCheck = healed.trim().split(/\r?\n/)[0]?.trim() || "";
  const hasValidHeader =
    /^(graph|flowchart|sequenceDiagram|classDiagram|stateDiagram|erDiagram|journey|gantt|pie|requirementDiagram|gitGraph|c4context|c4container|c4component|c4dynamic|c4deployment|mindmap|timeline|sankey-beta|xychart-beta|block-beta|architecture-beta)\b/i.test(
      firstLineCheck,
    );

  if (!hasValidHeader) {
    // If the block starts immediately with a node edge or a subgraph, inject the missing header.
    if (
      /^\s*[A-Za-z0-9_-]+\s*(-->|==>|-.->|===>)\s*[A-Za-z0-9_-]/.test(firstLineCheck) ||
      /^\s*subgraph\b/i.test(firstLineCheck)
    ) {
      healed = "graph TD\n" + healed;
    }
  }

  // Missing newline after direction (e.g. "graph TDSubgraph")
  if (/^graph\s+(TD|LR|BT|RL)[A-Za-z]/m.test(healed)) {
    healed = healed.replace(/^(graph\s+(?:TD|LR|BT|RL))([A-Za-z])/m, "$1\n$2");
  }
  // Smashed subgraph keyword
  healed = healed.replace(/(subgraph)(\S)/g, "$1 $2");

  let sanitized = healed
    .replace(/^(graph\s+(?:TB|TD|BT|RL|LR))\s*([\s\S]*)$/i, (_full, starter, rest) => {
      const normalizedRest = String(rest)
        .replace(/^\|+\s*/, "")
        .trimStart();
      return normalizedRest ? `${starter}\n${normalizedRest}` : String(starter);
    })
    .replace(/^(flowchart\s+(?:TB|TD|BT|RL|LR))\s*([\s\S]*)$/i, (_full, starter, rest) => {
      const normalizedRest = String(rest)
        .replace(/^\|+\s*/, "")
        .trimStart();
      return normalizedRest ? `${starter}\n${normalizedRest}` : String(starter);
    })
    .replace(/^(erdiagram)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `erDiagram\n${String(rest).trimStart()}` : "erDiagram",
    )
    .replace(/^(classdiagram)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `classDiagram\n${String(rest).trimStart()}` : "classDiagram",
    )
    .replace(/^(statediagram(?:-v2)?)\s*(.+)$/i, (_full, starter, rest) =>
      String(rest).trim() ? `${starter}\n${String(rest).trimStart()}` : String(starter),
    )
    .replace(/^(sequencediagram)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `sequenceDiagram\n${String(rest).trimStart()}` : "sequenceDiagram",
    )
    .replace(/^(mindmap)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `mindmap\n${String(rest).trimStart()}` : "mindmap",
    )
    .replace(/^(journey)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `journey\n${String(rest).trimStart()}` : "journey",
    )
    .replace(/^(timeline)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `timeline\n${String(rest).trimStart()}` : "timeline",
    )
    .replace(/^(gantt)\s*(.+)$/i, (_full, _starter, rest) =>
      String(rest).trim() ? `gantt\n${String(rest).trimStart()}` : "gantt",
    );

  const firstLine = sanitized.split(/\r?\n/, 1)[0]?.trim().toLowerCase() ?? "";
  if (firstLine.startsWith("erdiagram")) {
    sanitized = sanitized
      .split(/\r?\n/)
      .map((line, index) => {
        if (index === 0) {
          return line;
        }
        let nextLine = line
          .replace(/^\|\s*([A-Za-z_][\w]*)\s*\|\s*/, "$1 ")
          .replace(/\s*\|\s*$/, "")
          .replace(/\s+\|\s*\|\s*--/g, " ||--")
          .replace(/^(\s*[A-Za-z_][\w]*)\s+\|\s*--/g, "$1 |--")
          .replace(/--\s*\|\s*\|/g, "--|| ");
        nextLine = nextLine.replace(
          /(:\s*[^:\n]+?)\s+(?=\|?[A-Za-z_][\w]*\s+(?:[|o{}.\-"]|--))/g,
          "$1\n",
        );
        return nextLine
          .split(/\r?\n/)
          .map((candidate) => {
            const trimmed = candidate.trim();
            if (!trimmed) {
              return "";
            }
            return sanitizeErRelation(trimmed) ?? trimmed;
          })
          .filter(Boolean)
          .join("\n");
      })
      .join("\n");
    return sanitized;
  }

  if (firstLine.startsWith("classdiagram")) {
    const lines = repairDetachedClassMembers(sanitized.split(/\r?\n/));
    const hasDirection = lines.some(
      (line, index) => index > 0 && line.trim().toLowerCase().startsWith("direction "),
    );
    const nextLines = lines
      .map((line, index) => {
        if (index === 0) {
          return line;
        }
        return sanitizeClassRelation(line) ?? sanitizeClassAttribute(line);
      })
      .filter((line) => line.trim().length > 0);
    if (!hasDirection) {
      nextLines.splice(1, 0, "direction TB");
    }
    return nextLines.join("\n");
  }

  if (firstLine.startsWith("mindmap")) {
    const mindmapLines = repairMindmapStructure(healed.split(/\r?\n/));
    return [
      mindmapLines[0],
      ...mindmapLines.slice(1).map((line) => sanitizeMindmapLine(line)),
    ].join("\n");
  }

  if (firstLine.startsWith("journey")) {
    const journeyLines = healed.split(/\r?\n/);
    return [
      journeyLines[0],
      ...journeyLines.slice(1).map((line) => sanitizeJourneyLine(line)),
    ].join("\n");
  }

  if (firstLine.startsWith("timeline")) {
    const timelineLines = healed.split(/\r?\n/);
    return [
      timelineLines[0],
      ...timelineLines.slice(1).map((line) => sanitizeTimelineLine(line)),
    ].join("\n");
  }

  if (firstLine.startsWith("gantt")) {
    const ganttLines = healed.split(/\r?\n/);
    return [ganttLines[0], ...ganttLines.slice(1).map((line) => sanitizeGanttLine(line))].join(
      "\n",
    );
  }

  if (!(firstLine.startsWith("flowchart") || firstLine.startsWith("graph"))) {
    return sanitized;
  }

  const complexLabelPattern = /([A-Za-z][\w-]*)\[((?:[^\[\]]|\[[^\]]*\])*)\]/g;
  return sanitized
    .split(/\r?\n/)
    .flatMap((line) => {
      const trimmed = line.trim();
      if (
        !trimmed ||
        trimmed.startsWith("style ") ||
        trimmed.startsWith("classDef ") ||
        trimmed.startsWith("class ") ||
        trimmed.startsWith("linkStyle ")
      ) {
        return [line];
      }
      const normalizedLine = line
        .replace(/(-->|==>|-.->)\s+\|/g, "$1|")
        .replace(/(-->|==>|-.->)\|\s*([^|]+?)\s*\|/g, (_full, arrow, label) => {
          const normalizedLabel = String(label).trim();
          return `${String(arrow)}|${normalizedLabel}|`;
        })
        .replace(/\s+\|\|\s+/g, "\n")
        .replace(/\|\|\s+/g, "\n")
        .replace(/\s+\|\|/g, "\n")
        .replace(/\s+\|\|\s+(?=[A-Za-z][\w-]*\s+(?:\-{1,2}|\.?-{2,}\.?|={2,})[->])/g, "\n")
        .replace(/\|\|\s*(?=[A-Za-z][\w-]*\s+(?:\-{1,2}|\.?-{2,}\.?|={2,})[->])/g, "\n");

      return normalizedLine.split(/\r?\n/).map((segment) =>
        segment.replace(complexLabelPattern, (full, nodeId, rawLabel) => {
          const label = String(rawLabel).trim();
          if (!label) {
            return full;
          }
          if (label.startsWith('"') && label.endsWith('"')) {
            return full;
          }
          if (!/[(),.:;'"]/.test(label)) {
            return full;
          }
          const escaped = label.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
          return `${nodeId}["${escaped}"]`;
        }),
      );
    })
    .join("\n");
}
