"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Box,
  Compass,
  Download,
  Eye,
  EyeOff,
  Hand,
  Maximize2,
  Move,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Search,
  Sparkles,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

export interface KnowledgeGraphNode {
  id: string;
  label: string;
  category: string;
  color: string;
  size?: number;
  summary?: string;
  tags?: string[];
  metadata?: Record<string, string | number | boolean | null | undefined>;
}

export interface KnowledgeGraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  category?: string;
  color?: string;
}

export interface KnowledgeGraphLegendItem {
  key: string;
  label: string;
  color: string;
  count?: number;
}

export interface KnowledgeGraphAction {
  label: string;
  variant?: "primary" | "secondary" | "danger";
  onClick: (node: KnowledgeGraphNode) => void;
}

interface KnowledgeGraphViewerProps {
  title: string;
  subtitle?: string;
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
  nodeLegend?: KnowledgeGraphLegendItem[];
  edgeLegend?: KnowledgeGraphLegendItem[];
  actions?: KnowledgeGraphAction[];
  emptyMessage?: string;
  heightClassName?: string;
}

interface SimNode {
  raw: KnowledgeGraphNode;
  x: number;
  y: number;
  z: number;
  vx: number;
  vy: number;
  vz: number;
  pinned?: boolean;
}

interface ProjectedNode {
  sim: SimNode;
  sx: number;
  sy: number;
  depth: number;
  scale: number;
  radius: number;
}

export default function KnowledgeGraphViewer({
  title,
  subtitle,
  nodes,
  edges,
  nodeLegend,
  edgeLegend,
  actions = [],
  emptyMessage = "No graph nodes to display.",
  heightClassName = "h-[580px]",
}: KnowledgeGraphViewerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [hiddenCategories, setHiddenCategories] = useState<Set<string>>(() => new Set());
  const [hiddenEdgeCategories, setHiddenEdgeCategories] = useState<Set<string>>(() => new Set());
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hoveredInfo, setHoveredInfo] = useState<{
    node: KnowledgeGraphNode;
    x: number;
    y: number;
    degree: number;
  } | null>(null);

  const [interactionMode, setInteractionMode] = useState<"orbit" | "pan">("orbit");
  const [is3D, setIs3D] = useState(true);
  const [physicsRunning, setPhysicsRunning] = useState(true);
  const [autoRotate, setAutoRotate] = useState(false);
  const [showLegends, setShowLegends] = useState(true);
  const [zoomDisplay, setZoomDisplay] = useState(100);

  // Camera & simulation mutable state for 60fps Canvas loop
  const cameraRef = useRef({
    yaw: 0.4,
    pitch: 0.25,
    zoom: 1,
    panX: 0,
    panY: 0,
  });
  const simNodesRef = useRef<SimNode[]>([]);
  const projectedRef = useRef<ProjectedNode[]>([]);
  const dragStateRef = useRef<{
    kind: "none" | "node" | "orbit" | "pan";
    nodeId?: string;
    lastX: number;
    lastY: number;
    moved: boolean;
  }>({ kind: "none", lastX: 0, lastY: 0, moved: false });

  // Build visible nodes/edges based on legend filters & search
  const visibleNodes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return nodes.filter((n) => {
      if (hiddenCategories.has(n.category)) return false;
      if (!q) return true;
      const hay =
        `${n.label} ${n.summary ?? ""} ${n.category} ${(n.tags ?? []).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
  }, [nodes, hiddenCategories, searchQuery]);

  const visibleNodeIds = useMemo(() => new Set(visibleNodes.map((n) => n.id)), [visibleNodes]);

  const visibleEdges = useMemo(
    () =>
      edges.filter((e) => {
        if (!visibleNodeIds.has(e.source) || !visibleNodeIds.has(e.target)) return false;
        if (e.category && hiddenEdgeCategories.has(e.category)) return false;
        return true;
      }),
    [edges, visibleNodeIds, hiddenEdgeCategories],
  );

  const degreeMap = useMemo(() => {
    const map = new Map<string, number>();
    for (const e of visibleEdges) {
      map.set(e.source, (map.get(e.source) ?? 0) + 1);
      map.set(e.target, (map.get(e.target) ?? 0) + 1);
    }
    return map;
  }, [visibleEdges]);

  const computedNodeLegend = useMemo<KnowledgeGraphLegendItem[]>(() => {
    if (nodeLegend && nodeLegend.length > 0) return nodeLegend;
    const counts = new Map<string, { color: string; count: number }>();
    for (const n of nodes) {
      const prev = counts.get(n.category);
      counts.set(n.category, { color: prev?.color ?? n.color, count: (prev?.count ?? 0) + 1 });
    }
    return Array.from(counts.entries()).map(([key, info]) => ({
      key,
      label: key,
      color: info.color,
      count: info.count,
    }));
  }, [nodeLegend, nodes]);

  const computedEdgeLegend = useMemo<KnowledgeGraphLegendItem[]>(() => {
    if (edgeLegend && edgeLegend.length > 0) return edgeLegend;
    const counts = new Map<string, { color: string; count: number }>();
    for (const e of edges) {
      const cat = e.category || e.label || "link";
      const prev = counts.get(cat);
      counts.set(cat, {
        color: prev?.color ?? e.color ?? "#64748b",
        count: (prev?.count ?? 0) + 1,
      });
    }
    return Array.from(counts.entries()).map(([key, info]) => ({
      key,
      label: key,
      color: info.color,
      count: info.count,
    }));
  }, [edgeLegend, edges]);

  // Synchronize simulation nodes whenever visibleNodes changes
  useEffect(() => {
    const existing = new Map(simNodesRef.current.map((s) => [s.raw.id, s]));
    const count = Math.max(visibleNodes.length, 1);
    simNodesRef.current = visibleNodes.map((raw, idx) => {
      const prev = existing.get(raw.id);
      if (prev) {
        return { ...prev, raw };
      }
      // Fibonacci sphere initial layout for balanced 3D distribution
      const phi = Math.acos(1 - (2 * (idx + 0.5)) / count);
      const theta = Math.PI * (1 + Math.sqrt(5)) * idx;
      const r = 130 + (idx % 3) * 24;
      return {
        raw,
        x: r * Math.sin(phi) * Math.cos(theta),
        y: r * Math.sin(phi) * Math.sin(theta),
        z: r * Math.cos(phi),
        vx: 0,
        vy: 0,
        vz: 0,
      };
    });
  }, [visibleNodes]);

  const selectedNode = useMemo(
    () => visibleNodes.find((n) => n.id === selectedNodeId) ?? null,
    [visibleNodes, selectedNodeId],
  );

  const selectedNeighbors = useMemo(() => {
    if (!selectedNode) return [];
    const neighbors: Array<{ node: KnowledgeGraphNode; relation: string }> = [];
    const byId = new Map(visibleNodes.map((n) => [n.id, n]));
    for (const e of visibleEdges) {
      if (e.source === selectedNode.id) {
        const target = byId.get(e.target);
        if (target) neighbors.push({ node: target, relation: e.label || e.category || "linked" });
      } else if (e.target === selectedNode.id) {
        const source = byId.get(e.source);
        if (source) neighbors.push({ node: source, relation: e.label || e.category || "linked" });
      }
    }
    return neighbors;
  }, [selectedNode, visibleNodes, visibleEdges]);

  const adjustZoom = useCallback((factor: number) => {
    const next = Math.max(0.35, Math.min(3.5, cameraRef.current.zoom * factor));
    cameraRef.current.zoom = next;
    setZoomDisplay(Math.round(next * 100));
  }, []);

  const rotateBy = useCallback((dYaw: number, dPitch: number) => {
    cameraRef.current.yaw += dYaw;
    cameraRef.current.pitch = Math.max(-1.35, Math.min(1.35, cameraRef.current.pitch + dPitch));
  }, []);

  const panBy = useCallback((dx: number, dy: number) => {
    cameraRef.current.panX += dx;
    cameraRef.current.panY += dy;
  }, []);

  const resetView = useCallback(() => {
    cameraRef.current = { yaw: 0.4, pitch: 0.25, zoom: 1, panX: 0, panY: 0 };
    setZoomDisplay(100);
    simNodesRef.current = simNodesRef.current.map((sim) =>
      sim.pinned ? { ...sim, pinned: false } : sim,
    );
  }, []);

  const exportPng = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const url = canvas.toDataURL("image/png");
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${title.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "knowledge-graph"}.png`;
    anchor.click();
  }, [title]);

  // Main 3D Force-Directed + Perspective Render Loop
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId = 0;

    const stepPhysics = () => {
      const sims = simNodesRef.current;
      const n = sims.length;
      if (n === 0) return;

      const byId = new Map(sims.map((s) => [s.raw.id, s]));
      const repulsion = 2200;
      const damping = 0.86;
      const centerPull = 0.012;

      for (let i = 0; i < n; i++) {
        const a = sims[i];
        if (a.pinned) continue;
        // Centering gravity
        a.vx -= a.x * centerPull;
        a.vy -= a.y * centerPull;
        a.vz -= (is3D ? a.z : a.z * 0.25) * centerPull;

        for (let j = i + 1; j < n; j++) {
          const b = sims[j];
          const dx = a.x - b.x;
          const dy = a.y - b.y;
          const dz = is3D ? a.z - b.z : 0;
          const distSq = dx * dx + dy * dy + dz * dz + 40;
          const force = repulsion / distSq;
          const fx = (dx / Math.sqrt(distSq)) * force;
          const fy = (dy / Math.sqrt(distSq)) * force;
          const fz = (dz / Math.sqrt(distSq)) * force;
          if (!a.pinned) {
            a.vx += fx;
            a.vy += fy;
            a.vz += fz;
          }
          if (!b.pinned) {
            b.vx -= fx;
            b.vy -= fy;
            b.vz -= fz;
          }
        }
      }

      // Spring attraction along edges
      for (const edge of visibleEdges) {
        const a = byId.get(edge.source);
        const b = byId.get(edge.target);
        if (!a || !b) continue;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const dz = is3D ? b.z - a.z : 0;
        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1;
        const targetLen = 95;
        const spring = (dist - targetLen) * 0.035;
        const fx = (dx / dist) * spring;
        const fy = (dy / dist) * spring;
        const fz = (dz / dist) * spring;
        if (!a.pinned) {
          a.vx += fx;
          a.vy += fy;
          a.vz += fz;
        }
        if (!b.pinned) {
          b.vx -= fx;
          b.vy -= fy;
          b.vz -= fz;
        }
      }

      for (const s of sims) {
        if (s.pinned) {
          s.vx = 0;
          s.vy = 0;
          s.vz = 0;
          continue;
        }
        s.vx *= damping;
        s.vy *= damping;
        s.vz *= damping;
        s.x += s.vx;
        s.y += s.vy;
        s.z = is3D ? s.z + s.vz : s.z * 0.85;
      }
    };

    const draw = () => {
      const container = containerRef.current;
      const width = container?.clientWidth || 760;
      const height = container?.clientHeight || 540;
      const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;

      if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
        canvas.width = Math.floor(width * dpr);
        canvas.height = Math.floor(height * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, width, height);

      if (autoRotate && dragStateRef.current.kind === "none") {
        cameraRef.current.yaw += 0.004;
      }

      if (physicsRunning) {
        stepPhysics();
      }

      const cam = cameraRef.current;
      const cosY = Math.cos(cam.yaw);
      const sinY = Math.sin(cam.yaw);
      const cosP = Math.cos(cam.pitch);
      const sinP = Math.sin(cam.pitch);
      const focal = 560;
      const cx = width / 2 + cam.panX;
      const cy = height / 2 + cam.panY;

      const projected: ProjectedNode[] = simNodesRef.current.map((sim) => {
        const zVal = is3D ? sim.z : 0;
        // Yaw rotation around Y
        const x1 = sim.x * cosY - zVal * sinY;
        const z1 = sim.x * sinY + zVal * cosY;
        // Pitch rotation around X
        const y2 = sim.y * cosP - z1 * sinP;
        const z2 = sim.y * sinP + z1 * cosP;

        const perspective = is3D ? focal / Math.max(160, focal + z2) : 1;
        const scale = perspective * cam.zoom;
        const baseR = sim.raw.size ?? 10;
        const degBoost = Math.min(6, (degreeMap.get(sim.raw.id) ?? 0) * 0.7);

        return {
          sim,
          sx: cx + x1 * scale,
          sy: cy + y2 * scale,
          depth: z2,
          scale,
          radius: Math.max(5, (baseR + degBoost) * Math.min(1.8, Math.max(0.55, scale))),
        };
      });

      projectedRef.current = projected;
      const projById = new Map(projected.map((p) => [p.sim.raw.id, p]));

      // Draw subtle radial grid in center
      ctx.strokeStyle = "rgba(148, 163, 184, 0.08)";
      ctx.lineWidth = 1;
      for (const r of [90, 180, 270]) {
        ctx.beginPath();
        ctx.arc(cx, cy, r * cam.zoom, 0, Math.PI * 2);
        ctx.stroke();
      }

      // Draw edges
      for (const edge of visibleEdges) {
        const a = projById.get(edge.source);
        const b = projById.get(edge.target);
        if (!a || !b) continue;

        const isHighlighted =
          selectedNodeId && (edge.source === selectedNodeId || edge.target === selectedNodeId);
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.strokeStyle = isHighlighted
          ? edge.color || "#38bdf8"
          : edge.color
            ? `${edge.color}66`
            : "rgba(148, 163, 184, 0.32)";
        ctx.lineWidth = isHighlighted ? 2.2 : 1.15;
        ctx.stroke();

        if (isHighlighted && edge.label) {
          const mx = (a.sx + b.sx) / 2;
          const my = (a.sy + b.sy) / 2;
          ctx.font = "600 10px ui-sans-serif, system-ui, sans-serif";
          ctx.fillStyle = "rgba(226, 232, 240, 0.9)";
          ctx.textAlign = "center";
          ctx.fillText(edge.label, mx, my - 4);
        }
      }

      // Painter's algorithm depth sort (back to front)
      const sorted = [...projected].sort((a, b) => b.depth - a.depth);

      for (const p of sorted) {
        const isSelected = p.sim.raw.id === selectedNodeId;
        const isHovered = hoveredInfo?.node.id === p.sim.raw.id;
        const dimmed =
          selectedNodeId &&
          !isSelected &&
          !visibleEdges.some(
            (e) =>
              (e.source === selectedNodeId && e.target === p.sim.raw.id) ||
              (e.target === selectedNodeId && e.source === p.sim.raw.id),
          );

        ctx.globalAlpha = dimmed ? 0.32 : 1;

        // Outer glow
        if (isSelected || isHovered) {
          ctx.beginPath();
          ctx.arc(p.sx, p.sy, p.radius + 6, 0, Math.PI * 2);
          ctx.fillStyle = `${p.sim.raw.color}44`;
          ctx.fill();
        }

        // 3D sphere radial gradient
        const grad = ctx.createRadialGradient(
          p.sx - p.radius * 0.32,
          p.sy - p.radius * 0.32,
          p.radius * 0.12,
          p.sx,
          p.sy,
          p.radius,
        );
        grad.addColorStop(0, "#ffffffcc");
        grad.addColorStop(0.28, p.sim.raw.color);
        grad.addColorStop(1, "#0f172acc");

        ctx.beginPath();
        ctx.arc(p.sx, p.sy, p.radius, 0, Math.PI * 2);
        ctx.fillStyle = grad;
        ctx.fill();

        ctx.lineWidth = isSelected ? 2.4 : 1.2;
        ctx.strokeStyle = isSelected ? "#ffffff" : "rgba(255,255,255,0.45)";
        ctx.stroke();

        // Crisp label
        if (p.scale > 0.65 || isSelected || isHovered) {
          const text =
            p.sim.raw.label.length > 22 ? `${p.sim.raw.label.slice(0, 21)}…` : p.sim.raw.label;
          ctx.font = `${isSelected ? "700" : "600"} 11px ui-sans-serif, system-ui, sans-serif`;
          ctx.textAlign = "center";
          ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
          ctx.fillText(text, p.sx + 0.5, p.sy + p.radius + 13.5);
          ctx.fillStyle = "rgba(248, 250, 252, 0.94)";
          ctx.fillText(text, p.sx, p.sy + p.radius + 13);
        }

        ctx.globalAlpha = 1;
      }

      ctx.restore();
      animId = window.requestAnimationFrame(draw);
    };

    animId = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(animId);
  }, [autoRotate, degreeMap, hoveredInfo, is3D, physicsRunning, selectedNodeId, visibleEdges]);

  const hitTest = useCallback((clientX: number, clientY: number): ProjectedNode | null => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    // Check front-most first
    const sorted = [...projectedRef.current].sort((a, b) => a.depth - b.depth);
    for (const p of sorted) {
      const dx = x - p.sx;
      const dy = y - p.sy;
      if (dx * dx + dy * dy <= (p.radius + 6) * (p.radius + 6)) {
        return p;
      }
    }
    return null;
  }, []);

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const hit = hitTest(e.clientX, e.clientY);
    if (hit) {
      hit.sim.pinned = true;
      dragStateRef.current = {
        kind: "node",
        nodeId: hit.sim.raw.id,
        lastX: e.clientX,
        lastY: e.clientY,
        moved: false,
      };
      return;
    }
    const mode = e.shiftKey || interactionMode === "pan" ? "pan" : "orbit";
    dragStateRef.current = {
      kind: mode,
      lastX: e.clientX,
      lastY: e.clientY,
      moved: false,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragStateRef.current;
    const dx = e.clientX - drag.lastX;
    const dy = e.clientY - drag.lastY;

    if (drag.kind !== "none") {
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) drag.moved = true;
      drag.lastX = e.clientX;
      drag.lastY = e.clientY;

      if (drag.kind === "node" && drag.nodeId) {
        const sim = simNodesRef.current.find((s) => s.raw.id === drag.nodeId);
        if (sim) {
          const cam = cameraRef.current;
          const cosY = Math.cos(-cam.yaw);
          const sinY = Math.sin(-cam.yaw);
          const worldDx = dx / Math.max(0.35, cam.zoom);
          const worldDy = dy / Math.max(0.35, cam.zoom);
          sim.x += worldDx * cosY;
          sim.z += is3D ? worldDx * sinY : 0;
          sim.y += worldDy;
        }
      } else if (drag.kind === "orbit") {
        rotateBy(dx * 0.008, dy * 0.008);
      } else if (drag.kind === "pan") {
        panBy(dx, dy);
      }
      return;
    }

    const hit = hitTest(e.clientX, e.clientY);
    if (hit && canvasRef.current) {
      const rect = canvasRef.current.getBoundingClientRect();
      setHoveredInfo({
        node: hit.sim.raw,
        x: e.clientX - rect.left,
        y: e.clientY - rect.top,
        degree: degreeMap.get(hit.sim.raw.id) ?? 0,
      });
    } else if (hoveredInfo) {
      setHoveredInfo(null);
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragStateRef.current;
    if (!drag.moved) {
      const hit = hitTest(e.clientX, e.clientY);
      setSelectedNodeId(hit ? hit.sim.raw.id : null);
    } else if (drag.kind === "node" && drag.nodeId && !physicsRunning) {
      // Keep stretched position when physics is paused
    }
    dragStateRef.current = { kind: "none", lastX: 0, lastY: 0, moved: false };
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    adjustZoom(e.deltaY < 0 ? 1.12 : 0.89);
  };

  const toggleCategory = (cat: string) => {
    setHiddenCategories((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  const toggleEdgeCategory = (cat: string) => {
    setHiddenEdgeCategories((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  return (
    <div
      data-testid="knowledge-graph-viewer"
      className="border-glass-border bg-surface-1/80 flex flex-col overflow-hidden rounded-2xl border shadow-xl backdrop-blur-xl"
    >
      {/* Top Control Header */}
      <div className="border-glass-border flex flex-wrap items-center justify-between gap-3 border-b bg-black/20 px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Sparkles size={15} className="text-primary shrink-0" />
            <h3 className="text-foreground truncate text-sm font-bold">{title}</h3>
            <span className="bg-primary/15 text-primary rounded-full px-2 py-0.5 text-[10px] font-bold">
              {visibleNodes.length} nodes · {visibleEdges.length} edges
            </span>
          </div>
          {subtitle && <p className="text-muted-foreground mt-0.5 truncate text-xs">{subtitle}</p>}
        </div>

        {/* Search + Control Panel Buttons */}
        <div className="flex flex-wrap items-center gap-1.5">
          <div className="relative">
            <Search
              size={13}
              className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2"
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter nodes..."
              aria-label="Filter graph nodes"
              className="border-glass-border bg-background/70 text-foreground placeholder:text-muted-foreground focus:border-primary/50 h-8 w-40 rounded-lg border pr-2 pl-7 text-xs outline-none"
            />
          </div>

          <button
            type="button"
            onClick={() => setInteractionMode((m) => (m === "orbit" ? "pan" : "orbit"))}
            title={
              interactionMode === "orbit"
                ? "Orbit mode (switch to Pan)"
                : "Pan mode (switch to Orbit)"
            }
            aria-label="Toggle Orbit or Pan mode"
            className={`border-glass-border inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium ${
              interactionMode === "pan"
                ? "bg-primary/20 text-primary"
                : "bg-background/60 text-foreground/80"
            }`}
          >
            {interactionMode === "orbit" ? <Compass size={13} /> : <Hand size={13} />}
            <span className="hidden sm:inline">
              {interactionMode === "orbit" ? "Orbit" : "Pan"}
            </span>
          </button>

          <button
            type="button"
            onClick={() => setIs3D((v) => !v)}
            aria-label="Toggle 3D or 2D mode"
            className={`border-glass-border inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium ${
              is3D ? "bg-primary/20 text-primary" : "bg-background/60 text-foreground/80"
            }`}
          >
            <Box size={13} />
            <span>{is3D ? "3D" : "2D"}</span>
          </button>

          <button
            type="button"
            onClick={() => setAutoRotate((v) => !v)}
            aria-label="Toggle auto rotate"
            title="Auto-rotate 3D graph"
            className={`border-glass-border inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium ${
              autoRotate ? "bg-primary/20 text-primary" : "bg-background/60 text-foreground/80"
            }`}
          >
            <RotateCw size={13} />
          </button>

          <button
            type="button"
            onClick={() => setPhysicsRunning((v) => !v)}
            aria-label={physicsRunning ? "Pause physics" : "Resume physics"}
            title={physicsRunning ? "Pause physics" : "Resume physics"}
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium"
          >
            {physicsRunning ? <Pause size={13} /> : <Play size={13} />}
          </button>

          <button
            type="button"
            onClick={() => adjustZoom(1.2)}
            aria-label="Zoom in"
            title="Zoom in"
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 w-8 items-center justify-center rounded-lg border"
          >
            <ZoomIn size={13} />
          </button>
          <span className="text-muted-foreground min-w-[38px] text-center font-mono text-[11px]">
            {zoomDisplay}%
          </span>
          <button
            type="button"
            onClick={() => adjustZoom(0.83)}
            aria-label="Zoom out"
            title="Zoom out"
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 w-8 items-center justify-center rounded-lg border"
          >
            <ZoomOut size={13} />
          </button>

          <button
            type="button"
            onClick={resetView}
            aria-label="Reset graph view"
            title="Reset / Fit view"
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs"
          >
            <RotateCcw size={13} />
          </button>

          <button
            type="button"
            onClick={() => setShowLegends((v) => !v)}
            aria-label="Toggle legends"
            title="Show or hide legends"
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs"
          >
            {showLegends ? <Eye size={13} /> : <EyeOff size={13} />}
          </button>

          <button
            type="button"
            onClick={exportPng}
            aria-label="Export graph PNG"
            title="Export PNG"
            className="border-glass-border bg-background/60 text-foreground/80 inline-flex h-8 w-8 items-center justify-center rounded-lg border"
          >
            <Download size={13} />
          </button>
        </div>
      </div>

      {/* Main Canvas + Legends + Inspector */}
      <div className={`relative flex min-h-0 flex-1 overflow-hidden ${heightClassName}`}>
        <div
          ref={containerRef}
          className="relative flex-1 overflow-hidden bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950/80"
        >
          {visibleNodes.length === 0 ? (
            <div className="text-muted-foreground flex h-full items-center justify-center p-6 text-sm">
              {emptyMessage}
            </div>
          ) : (
            <canvas
              ref={canvasRef}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerLeave={() => {
                dragStateRef.current.kind = "none";
                setHoveredInfo(null);
              }}
              onWheel={handleWheel}
              className="h-full w-full cursor-grab active:cursor-grabbing"
            />
          )}

          {/* Hover Pop-up Readable Card */}
          {hoveredInfo && (
            <div
              data-testid="graph-hover-card"
              style={{
                left: Math.min(Math.max(12, hoveredInfo.x + 14), 460),
                top: Math.max(12, hoveredInfo.y - 12),
              }}
              className="border-glass-border pointer-events-none absolute z-20 w-64 rounded-xl border bg-slate-950/92 p-3 text-xs shadow-2xl backdrop-blur-md"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-bold text-white">{hoveredInfo.node.label}</span>
                <span
                  className="rounded-full px-2 py-0.5 text-[10px] font-bold uppercase"
                  style={{
                    backgroundColor: `${hoveredInfo.node.color}28`,
                    color: hoveredInfo.node.color,
                  }}
                >
                  {hoveredInfo.node.category}
                </span>
              </div>
              {hoveredInfo.node.summary && (
                <p className="mt-1.5 line-clamp-3 text-[11px] leading-relaxed text-slate-300">
                  {hoveredInfo.node.summary}
                </p>
              )}
              <div className="mt-2 flex items-center justify-between text-[10px] text-slate-400">
                <span>{hoveredInfo.degree} connections</span>
                <span>Click to inspect · Drag to stretch</span>
              </div>
            </div>
          )}

          {/* Interactive Legends Overlay (Bottom-Left) */}
          {showLegends && (
            <div
              data-testid="graph-legends"
              className="border-glass-border absolute bottom-3 left-3 z-10 max-w-xs space-y-2 rounded-xl border bg-slate-950/85 p-3 text-[11px] shadow-lg backdrop-blur-md"
            >
              <div>
                <div className="mb-1 text-[10px] font-bold tracking-wider text-slate-400 uppercase">
                  Nodes (click to filter)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {computedNodeLegend.map((item) => {
                    const hidden = hiddenCategories.has(item.key);
                    return (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => toggleCategory(item.key)}
                        className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 transition-opacity ${
                          hidden
                            ? "border-white/10 opacity-40"
                            : "border-white/15 bg-white/[0.05] text-slate-100"
                        }`}
                      >
                        <span
                          className="h-2.5 w-2.5 rounded-full"
                          style={{ backgroundColor: item.color }}
                        />
                        <span>{item.label}</span>
                        {item.count !== undefined && (
                          <span className="text-slate-400">({item.count})</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {computedEdgeLegend.length > 0 && (
                <div>
                  <div className="mb-1 text-[10px] font-bold tracking-wider text-slate-400 uppercase">
                    Edges
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {computedEdgeLegend.map((item) => {
                      const hidden = hiddenEdgeCategories.has(item.key);
                      return (
                        <button
                          key={item.key}
                          type="button"
                          onClick={() => toggleEdgeCategory(item.key)}
                          className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 transition-opacity ${
                            hidden
                              ? "border-white/10 opacity-40"
                              : "border-white/15 bg-white/[0.04] text-slate-200"
                          }`}
                        >
                          <span
                            className="h-0.5 w-3 rounded"
                            style={{ backgroundColor: item.color }}
                          />
                          <span>{item.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Directional Rotate & Pan Pad (Bottom-Right) */}
          <div className="border-glass-border absolute right-3 bottom-3 z-10 flex items-center gap-2 rounded-xl border bg-slate-950/85 p-2 shadow-lg backdrop-blur-md">
            <div className="grid grid-cols-3 gap-0.5">
              <div />
              <button
                type="button"
                aria-label="Rotate or pan up"
                onClick={() => (interactionMode === "pan" ? panBy(0, 35) : rotateBy(0, -0.2))}
                className="rounded p-1 text-slate-300 hover:bg-white/10"
              >
                <ArrowUp size={12} />
              </button>
              <div />
              <button
                type="button"
                aria-label="Rotate or pan left"
                onClick={() => (interactionMode === "pan" ? panBy(35, 0) : rotateBy(-0.25, 0))}
                className="rounded p-1 text-slate-300 hover:bg-white/10"
              >
                <ArrowLeft size={12} />
              </button>
              <button
                type="button"
                aria-label="Center graph"
                onClick={resetView}
                className="rounded p-1 text-slate-300 hover:bg-white/10"
              >
                <Maximize2 size={11} />
              </button>
              <button
                type="button"
                aria-label="Rotate or pan right"
                onClick={() => (interactionMode === "pan" ? panBy(-35, 0) : rotateBy(0.25, 0))}
                className="rounded p-1 text-slate-300 hover:bg-white/10"
              >
                <ArrowRight size={12} />
              </button>
              <div />
              <button
                type="button"
                aria-label="Rotate or pan down"
                onClick={() => (interactionMode === "pan" ? panBy(0, -35) : rotateBy(0, 0.2))}
                className="rounded p-1 text-slate-300 hover:bg-white/10"
              >
                <ArrowDown size={12} />
              </button>
              <div />
            </div>
            <div className="text-[10px] leading-tight text-slate-400">
              <div className="flex items-center gap-1">
                <Move size={10} /> Drag node to stretch
              </div>
              <div>Scroll to zoom · Shift+Drag pan</div>
            </div>
          </div>
        </div>

        {/* Node Inspector Drawer */}
        {selectedNode && (
          <aside
            data-testid="graph-node-inspector"
            className="border-glass-border bg-background/95 flex w-72 shrink-0 flex-col overflow-y-auto border-l p-4"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <span
                  className="inline-block rounded-full px-2 py-0.5 text-[10px] font-bold uppercase"
                  style={{
                    backgroundColor: `${selectedNode.color}25`,
                    color: selectedNode.color,
                  }}
                >
                  {selectedNode.category}
                </span>
                <h4 className="text-foreground mt-1.5 text-sm font-bold break-words">
                  {selectedNode.label}
                </h4>
              </div>
              <button
                type="button"
                aria-label="Close node inspector"
                onClick={() => setSelectedNodeId(null)}
                className="text-muted-foreground hover:text-foreground rounded-lg p-1"
              >
                <X size={14} />
              </button>
            </div>

            {selectedNode.summary && (
              <p className="text-foreground/80 mt-2.5 text-xs leading-relaxed whitespace-pre-wrap">
                {selectedNode.summary}
              </p>
            )}

            {selectedNode.tags && selectedNode.tags.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1">
                {selectedNode.tags.map((tag) => (
                  <span
                    key={tag}
                    className="border-glass-border bg-foreground/[0.04] text-muted-foreground rounded-md border px-2 py-0.5 text-[10px]"
                  >
                    #{tag}
                  </span>
                ))}
              </div>
            )}

            {selectedNode.metadata && Object.keys(selectedNode.metadata).length > 0 && (
              <div className="border-glass-border mt-3 space-y-1 border-t pt-3">
                <div className="text-muted-foreground text-[10px] font-bold tracking-wider uppercase">
                  Details
                </div>
                {Object.entries(selectedNode.metadata).map(([k, v]) =>
                  v !== undefined && v !== null && v !== "" ? (
                    <div key={k} className="flex justify-between gap-2 text-[11px]">
                      <span className="text-muted-foreground">{k}</span>
                      <span className="text-foreground truncate font-medium">{String(v)}</span>
                    </div>
                  ) : null,
                )}
              </div>
            )}

            {actions.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {actions.map((action) => (
                  <button
                    key={action.label}
                    type="button"
                    onClick={() => action.onClick(selectedNode)}
                    className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-opacity hover:opacity-90 ${
                      action.variant === "danger"
                        ? "border border-red-500/30 bg-red-500/15 text-red-400"
                        : action.variant === "primary"
                          ? "bg-primary text-primary-foreground"
                          : "border-glass-border bg-foreground/[0.05] text-foreground border"
                    }`}
                  >
                    {action.label}
                  </button>
                ))}
              </div>
            )}

            <div className="border-glass-border mt-4 border-t pt-3">
              <div className="text-muted-foreground mb-2 text-[10px] font-bold tracking-wider uppercase">
                Connected ({selectedNeighbors.length})
              </div>
              {selectedNeighbors.length === 0 ? (
                <p className="text-muted-foreground text-xs">No direct connections.</p>
              ) : (
                <div className="space-y-1">
                  {selectedNeighbors.slice(0, 20).map(({ node, relation }, idx) => (
                    <button
                      key={`${node.id}-${idx}`}
                      type="button"
                      onClick={() => setSelectedNodeId(node.id)}
                      className="border-glass-border hover:bg-foreground/[0.05] flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left text-xs"
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: node.color }}
                        />
                        <span className="text-foreground truncate">{node.label}</span>
                      </span>
                      <span className="text-muted-foreground shrink-0 text-[10px]">{relation}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
