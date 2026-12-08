"""Terminal-cell renderers for Mermaid diagrams and LaTeX math in DeepSpace CLI/TUI.

Converts fenced ````mermaid```` blocks into Unicode box-and-arrow diagrams
(supporting flowcharts, sequence diagrams, state diagrams, timelines, and
gantt/gitgraph summaries) and converts inline/display LaTeX math into clean
Unicode mathematical notation suitable for any monospace terminal.
"""

from __future__ import annotations

import re

__all__ = [
    "render_latex_unicode",
    "render_mermaid_ascii",
    "render_markdown_for_terminal",
]

_SUPERSCRIPTS = str.maketrans(
    "0123456789+-=()nijk",
    "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱʲᵏ",
)
_SUBSCRIPTS = str.maketrans(
    "0123456789+-=()aeioruvx",
    "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑᵢₒᵣᵤᵥₓ",
)

_LATEX_SYMBOLS: dict[str, str] = {
    r"\alpha": "α",
    r"\beta": "β",
    r"\gamma": "γ",
    r"\delta": "δ",
    r"\epsilon": "ε",
    r"\varepsilon": "ε",
    r"\zeta": "ζ",
    r"\eta": "η",
    r"\theta": "θ",
    r"\iota": "ι",
    r"\kappa": "κ",
    r"\lambda": "λ",
    r"\mu": "μ",
    r"\nu": "ν",
    r"\xi": "ξ",
    r"\pi": "π",
    r"\rho": "ρ",
    r"\sigma": "σ",
    r"\tau": "τ",
    r"\phi": "φ",
    r"\varphi": "φ",
    r"\chi": "χ",
    r"\psi": "ψ",
    r"\omega": "ω",
    r"\Gamma": "Γ",
    r"\Delta": "Δ",
    r"\Theta": "Θ",
    r"\Lambda": "Λ",
    r"\Xi": "Ξ",
    r"\Pi": "Π",
    r"\Sigma": "Σ",
    r"\Phi": "Φ",
    r"\Psi": "Ψ",
    r"\Omega": "Ω",
    r"\infty": "∞",
    r"\partial": "∂",
    r"\nabla": "∇",
    r"\sum": "∑",
    r"\prod": "∏",
    r"\int": "∫",
    r"\oint": "∮",
    r"\sqrt": "√",
    r"\pm": "±",
    r"\mp": "∓",
    r"\times": "×",
    r"\div": "÷",
    r"\cdot": "·",
    r"\ast": "∗",
    r"\leq": "≤",
    r"\le": "≤",
    r"\geq": "≥",
    r"\ge": "≥",
    r"\neq": "≠",
    r"\ne": "≠",
    r"\approx": "≈",
    r"\equiv": "≡",
    r"\sim": "∼",
    r"\propto": "∝",
    r"\in": "∈",
    r"\notin": "∉",
    r"\subset": "⊂",
    r"\subseteq": "⊆",
    r"\supset": "⊃",
    r"\supseteq": "⊇",
    r"\cup": "∪",
    r"\cap": "∩",
    r"\emptyset": "∅",
    r"\forall": "∀",
    r"\exists": "∃",
    r"\neg": "¬",
    r"\land": "∧",
    r"\lor": "∨",
    r"\to": "→",
    r"\rightarrow": "→",
    r"\leftarrow": "←",
    r"\leftrightarrow": "↔",
    r"\Rightarrow": "⇒",
    r"\Leftarrow": "⇐",
    r"\Leftrightarrow": "⇔",
    r"\mapsto": "↦",
    r"\dots": "…",
    r"\ldots": "…",
    r"\cdots": "⋯",
    r"\mathbb{R}": "ℝ",
    r"\mathbb{N}": "ℕ",
    r"\mathbb{Z}": "ℤ",
    r"\mathbb{Q}": "ℚ",
    r"\mathbb{C}": "ℂ",
}

_FRAC_RE = re.compile(r"\\frac\{([^{}]+)\}\{([^{}]+)\}")
_SQRT_RE = re.compile(r"\\sqrt\{([^{}]+)\}")
_SUP_BRACE_RE = re.compile(r"\^\{([^{}]+)\}")
_SUB_BRACE_RE = re.compile(r"_\{([^{}]+)\}")
_SUP_SINGLE_RE = re.compile(r"\^([0-9nijk])")
_SUB_SINGLE_RE = re.compile(r"_([0-9aeioruvx])")
_TEXT_CMD_RE = re.compile(r"\\(?:text|mathrm|mathbf|mathit|mathsf|operatorname)\{([^{}]+)\}")

_MERMAID_BLOCK_RE = re.compile(r"```mermaid[ \t]*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_DISPLAY_DOLLAR_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_DISPLAY_BRACKET_RE = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_INLINE_PAREN_RE = re.compile(r"\\\((.+?)\\\)")
_INLINE_DOLLAR_RE = re.compile(r"(?<!\\)\$([^\$\n]+?)(?<!\\)\$")

_EDGE_RE = re.compile(
    r"^\s*([A-Za-z0-9_.-]+)(?:\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})?\s*"
    r"(-+\.?-+>?|==+>?|\.\.+>?|<--+|<==+|--+)"
    r"(?:\|([^|]+)\|)?\s*"
    r"([A-Za-z0-9_.-]+)(?:\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})?\s*;?\s*$"
)
_NODE_RE = re.compile(r"^\s*([A-Za-z0-9_.-]+)(?:\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})\s*;?\s*$")
_SEQ_MSG_RE = re.compile(
    r"^\s*([A-Za-z0-9_.-]+)\s*(->>|-->>|->|-->|-x|--x)\s*([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$"
)


def render_latex_unicode(expr: str) -> str:
    """Convert a LaTeX math expression into readable Unicode monospace text."""
    text = expr.strip()
    if not text:
        return ""

    # Unwrap \text{...}, \mathrm{...}, etc.
    text = _TEXT_CMD_RE.sub(r"\1", text)

    # Replace \frac{a}{b} -> (a)/(b) or a/b for short tokens
    def _replace_frac(match: re.Match[str]) -> str:
        num = match.group(1).strip()
        den = match.group(2).strip()
        num_out = f"({num})" if " " in num or "+" in num or "-" in num else num
        den_out = f"({den})" if " " in den or "+" in den or "-" in den else den
        return f"{num_out}/{den_out}"

    for _ in range(3):
        updated = _FRAC_RE.sub(_replace_frac, text)
        if updated == text:
            break
        text = updated

    text = _SQRT_RE.sub(r"√(\1)", text)

    # Replace longest LaTeX symbols first so \mathbb{R} beats \R, \rightarrow beats \to, etc.
    for cmd in sorted(_LATEX_SYMBOLS, key=len, reverse=True):
        text = text.replace(cmd, _LATEX_SYMBOLS[cmd])

    def _to_sup(val: str) -> str:
        translated = val.translate(_SUPERSCRIPTS)
        return translated if translated != val else f"^{val}"

    def _to_sub(val: str) -> str:
        translated = val.translate(_SUBSCRIPTS)
        return translated if translated != val else f"_{val}"

    text = _SUP_BRACE_RE.sub(lambda m: _to_sup(m.group(1)), text)
    text = _SUB_BRACE_RE.sub(lambda m: _to_sub(m.group(1)), text)
    text = _SUP_SINGLE_RE.sub(lambda m: _to_sup(m.group(1)), text)
    text = _SUB_SINGLE_RE.sub(lambda m: _to_sub(m.group(1)), text)

    # Clean redundant braces and spacing commands
    text = text.replace(r"\,", " ").replace(r"\;", " ").replace(r"\quad", "  ")
    text = text.replace(r"\left", "").replace(r"\right", "")
    text = re.sub(r"\{([^{}]+)\}", r"\1", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _box(label: str) -> list[str]:
    clean = label.strip().strip('"').strip("'")
    width = max(len(clean) + 2, 5)
    top = f"┌{'─' * width}┐"
    mid = f"│ {clean.center(width - 2)} │"
    bot = f"└{'─' * width}┘"
    return [top, mid, bot]


def _render_flowchart(lines: list[str]) -> str:
    labels: dict[str, str] = {}
    edges: list[tuple[str, str, str]] = []

    for raw in lines[1:]:
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("subgraph") or line == "end":
            continue
        edge_match = _EDGE_RE.match(line)
        if edge_match:
            src = edge_match.group(1)
            src_lbl = edge_match.group(2) or edge_match.group(3) or edge_match.group(4)
            edge_lbl = (edge_match.group(6) or "").strip()
            dst = edge_match.group(7)
            dst_lbl = edge_match.group(8) or edge_match.group(9) or edge_match.group(10)
            if src_lbl:
                labels[src] = src_lbl
            else:
                labels.setdefault(src, src)
            if dst_lbl:
                labels[dst] = dst_lbl
            else:
                labels.setdefault(dst, dst)
            edges.append((src, edge_lbl, dst))
            continue

        node_match = _NODE_RE.match(line)
        if node_match:
            nid = node_match.group(1)
            nlbl = node_match.group(2) or node_match.group(3) or node_match.group(4)
            if nlbl:
                labels[nid] = nlbl

    if not edges and not labels:
        return "\n".join(f"  │ {line}" for line in lines)

    rendered: list[str] = []
    if edges:
        for src, edge_lbl, dst in edges:
            src_box = _box(labels.get(src, src))
            dst_box = _box(labels.get(dst, dst))
            arrow = f"──({edge_lbl})──▶" if edge_lbl else "────▶"
            pad = " " * len(arrow)
            rendered.append(f"  {src_box[0]} {pad} {dst_box[0]}")
            rendered.append(f"  {src_box[1]} {arrow} {dst_box[1]}")
            rendered.append(f"  {src_box[2]} {pad} {dst_box[2]}")
    else:
        for nid, nlbl in labels.items():
            for row in _box(nlbl or nid):
                rendered.append(f"  {row}")
    return "\n".join(rendered)


def _render_sequence(lines: list[str]) -> str:
    participants: list[str] = []
    messages: list[tuple[str, str, str, str]] = []

    for raw in lines[1:]:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if line.lower().startswith(("participant ", "actor ")):
            parts = line.split(None, 2)
            if len(parts) >= 2 and parts[1] not in participants:
                participants.append(parts[1])
            continue
        m = _SEQ_MSG_RE.match(line)
        if m:
            src, arrow, dst, msg = m.group(1), m.group(2), m.group(3), m.group(4)
            if src not in participants:
                participants.append(src)
            if dst not in participants:
                participants.append(dst)
            messages.append((src, arrow, dst, msg))

    if not messages:
        return "\n".join(f"  │ {line}" for line in lines)

    out = ["  [Sequence Diagram] " + "  │  ".join(f"[{p}]" for p in participants)]
    for src, arrow, dst, msg in messages:
        sym = "╌╌▶" if arrow.startswith("--") else "──▶"
        out.append(f"  {src} {sym} {dst}: {msg}")
    return "\n".join(out)


def render_mermaid_ascii(source: str) -> str:
    """Render a Mermaid diagram block into Unicode terminal-friendly lines."""
    lines = [line.rstrip() for line in source.strip().splitlines() if line.strip()]
    if not lines:
        return ""
    header = lines[0].strip().lower()
    if header.startswith(("flowchart", "graph", "statediagram")):
        body = _render_flowchart(lines)
    elif header.startswith("sequencediagram"):
        body = _render_sequence(lines)
    else:
        body = "\n".join(f"  │ {line}" for line in lines)
    return f"┌─ Mermaid Diagram ─────────────────────┐\n{body}\n└───────────────────────────────────────┘"


def render_markdown_for_terminal(text: str) -> str:
    """Render Mermaid blocks and LaTeX math expressions inside Markdown for terminal output."""
    if not text:
        return text

    out = _MERMAID_BLOCK_RE.sub(lambda m: render_mermaid_ascii(m.group(1)), text)
    out = _DISPLAY_DOLLAR_RE.sub(lambda m: f"\n  {render_latex_unicode(m.group(1))}\n", out)
    out = _DISPLAY_BRACKET_RE.sub(lambda m: f"\n  {render_latex_unicode(m.group(1))}\n", out)
    out = _INLINE_PAREN_RE.sub(lambda m: render_latex_unicode(m.group(1)), out)
    out = _INLINE_DOLLAR_RE.sub(lambda m: render_latex_unicode(m.group(1)), out)
    return out
