"""Unit tests for DeepSpace terminal Mermaid/LaTeX renderers and inline mini CLI."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest

from app.deepspace.cli.main import _build_parser
from app.deepspace.cli.mini import run_deepspace_mini
from app.deepspace.cli.terminal_render import (
    render_latex_unicode,
    render_markdown_for_terminal,
    render_mermaid_ascii,
)

pytestmark = pytest.mark.unit_no_db


def test_render_latex_unicode_transforms_symbols_fractions_and_scripts() -> None:
    rendered = render_latex_unicode(r"\frac{\alpha^2 + x_i}{\sqrt{n}} \leq \infty")
    assert "α²" in rendered
    assert "xᵢ" in rendered
    assert "√(n)" in rendered
    assert "≤ ∞" in rendered


def test_render_mermaid_ascii_renders_flowchart_and_sequence() -> None:
    flowchart = render_mermaid_ascii("flowchart LR\n  A[Start] -->|ok| B[Done]")
    assert "Mermaid Diagram" in flowchart
    assert "Start" in flowchart
    assert "Done" in flowchart
    assert "──(ok)──▶" in flowchart

    seq = render_mermaid_ascii("sequenceDiagram\n  Client->>API: POST /stream")
    assert "[Sequence Diagram]" in seq
    assert "Client ──▶ API: POST /stream" in seq


def test_render_markdown_for_terminal_transforms_mixed_content() -> None:
    md = (
        "Here is the flow:\n\n"
        "```mermaid\n"
        "flowchart TD\n"
        "  A[Input] --> B[Output]\n"
        "```\n\n"
        "And the cost is $O(n^2)$ with $\\alpha \\to 0$."
    )
    out = render_markdown_for_terminal(md)
    assert "Mermaid Diagram" in out
    assert "Input" in out
    assert "Output" in out
    assert "O(n²)" in out
    assert "α → 0" in out


def test_run_deepspace_mini_inline_scrollback_streams_and_renders(tmp_path: Path) -> None:
    class _FakeClient:
        def list_workspaces(self):
            return {"workspaces": []}

        def create_workspace(self, *, name: str, path: str):
            return {"id": "ws-1", "name": name, "path": path}

        def list_chats(self):
            return {"conversations": []}

        def create_chat(self, *, title: str = "DeepSpace TUI"):
            return {"id": "conv-1", "title": title}

        def set_conversation_workspace(self, conversation_id: str, workspace: str):
            return {"ok": True}

        def get_recovery_state(self, conversation_id: str):
            return {"resumable": False}

        def get_chat(self, conversation_id: str):
            return {"messages": []}

        def stream_turn(self, **kwargs):
            yield ("delta", {"text": "Value is $x^2$"})
            yield ("done", {})

    inp = io.StringIO("/help\nhello\n/quit\n")
    out = io.StringIO()
    with patch("app.deepspace.cli.tui.get_averqel_home", return_value=tmp_path):
        rc = run_deepspace_mini(
            str(tmp_path),
            client=_FakeClient(),  # type: ignore[arg-type]
            input_stream=inp,
            output_stream=out,
        )
    assert rc == 0
    transcript = out.getvalue()
    assert "DeepSpace Mini (inline scrollback)" in transcript
    assert "Available commands:" in transcript
    assert "[YOU] hello" in transcript
    assert "Value is x²" in transcript


def test_cli_parser_supports_mini_pair_and_machine_subcommands() -> None:
    parser = _build_parser()
    mini_args = parser.parse_args(["mini", "/tmp"])
    assert mini_args.command == "mini"
    assert mini_args.path == "/tmp"

    tui_mini_args = parser.parse_args(["tui", "--mini"])
    assert tui_mini_args.command == "tui"
    assert tui_mini_args.mini is True

    pair_args = parser.parse_args(["pair", "consume", "--code", "abc", "--name", "laptop"])
    assert pair_args.command == "pair"
    assert pair_args.action == "consume"
    assert pair_args.code == "abc"
    assert pair_args.name == "laptop"

    machine_args = parser.parse_args(["machine", "list"])
    assert machine_args.command == "machine"
    assert machine_args.action == "list"
