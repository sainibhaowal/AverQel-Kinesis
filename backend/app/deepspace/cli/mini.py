"""Inline scrollback Mini CLI mode for DeepSpace.

Unlike the full-screen alternate-screen TUI, ``mini`` mode stays in normal
terminal scrollback so users can natively scroll, select, and copy output
while retaining workspace detection, slash commands, crash-recovery resume,
and terminal Mermaid/LaTeX rendering.
"""

from __future__ import annotations

import sys
from typing import Any, TextIO

from app.deepspace.cli.client import DeepSpaceApiClient, DeepSpaceApiError
from app.deepspace.cli.terminal_render import render_markdown_for_terminal
from app.deepspace.cli.tui import (
    SLASH_COMMANDS,
    DeepSpaceTuiController,
    detect_workspace_context,
)

__all__ = ["run_deepspace_mini"]


def _run_sync_turn(
    controller: DeepSpaceTuiController,
    prompt: str,
    *,
    out: TextIO,
    resume_from_checkpoint: bool = False,
    resume_approval_id: str | None = None,
    approval_decision: str | None = None,
) -> None:
    """Execute one turn synchronously in inline scrollback mode."""
    if not controller.conversation_id:
        try:
            controller._ensure_conversation_for_workspace()
        except DeepSpaceApiError as exc:
            print(f"\n✖ Could not initialize session: {exc.message}", file=out, flush=True)
            return
    if not controller.conversation_id:
        return

    if prompt:
        print(f"\n[YOU] {prompt}", file=out, flush=True)
    elif resume_from_checkpoint:
        print("\n[RESUMING FROM CHECKPOINT]", file=out, flush=True)

    print("[DEEPSPACE] ", end="", file=out, flush=True)
    chunks: list[str] = []
    replaced: str | None = None

    try:
        events = controller.client.stream_turn(
            conversation_id=controller.conversation_id,
            message=prompt,
            resume_from_checkpoint=resume_from_checkpoint,
            resume_approval_id=resume_approval_id,
            approval_decision=approval_decision,
        )
        for event, data in events:
            if event == "delta":
                chunk = data.get("text")
                if isinstance(chunk, str):
                    chunks.append(chunk)
                    print(chunk, end="", file=out, flush=True)
            elif event == "replace":
                rep = data.get("content")
                if isinstance(rep, str):
                    replaced = rep
            elif event == "tool_start":
                tool = data.get("tool_name") or data.get("name") or "tool"
                print(f"\n  ⚙ Running {tool}...", file=out, flush=True)
            elif event == "tool_result":
                tool = data.get("tool_name") or data.get("name") or "tool"
                print(f"  ✓ {tool} completed", file=out, flush=True)
            elif event == "approval_required":
                controller.pending_approval = data
                tool = data.get("tool_name") or "action"
                print(
                    f"\n⚠ Approval required for '{tool}'. Type /approve or /deny.",
                    file=out,
                    flush=True,
                )
            elif event == "error":
                msg = data.get("message") or "Turn failed"
                print(f"\n✖ Error: {msg}", file=out, flush=True)
    except DeepSpaceApiError as exc:
        print(f"\n✖ {exc.message}", file=out, flush=True)
        return

    print("", file=out, flush=True)
    full_text = replaced if replaced is not None else "".join(chunks)
    rendered = render_markdown_for_terminal(full_text)
    if rendered and rendered != full_text:
        print("\n--- Rendered Diagrams / Math ---", file=out, flush=True)
        print(rendered, file=out, flush=True)


def run_deepspace_mini(
    target_path: str | None = None,
    *,
    client: DeepSpaceApiClient | None = None,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
) -> int:
    """Run the inline scrollback DeepSpace Mini CLI."""
    out = output_stream or sys.stdout
    inp = input_stream or sys.stdin
    ws_ctx = detect_workspace_context(target_path)
    api_client = client or DeepSpaceApiClient()
    controller = DeepSpaceTuiController(client=api_client, workspace=ws_ctx)

    ws_ctx.averqel_home.mkdir(parents=True, exist_ok=True)
    branch = f" (git:{ws_ctx.branch})" if ws_ctx.branch else ""
    print(
        f"◈ DeepSpace Mini (inline scrollback) · {ws_ctx.workspace_root}{branch}",
        file=out,
        flush=True,
    )
    print(
        "  Type a message, /help for commands, or /quit to exit.",
        file=out,
        flush=True,
    )

    try:
        controller._ensure_conversation_for_workspace()
        if controller.resumable_checkpoint:
            print(
                "⚠ Interrupted turn detected from previous session. Type /resume to continue.",
                file=out,
                flush=True,
            )
    except DeepSpaceApiError as exc:
        print(f"✖ Backend connection warning: {exc.message}", file=out, flush=True)

    # Flush controller transcript updates to inline stdout when slash commands run.
    printed_count = len(controller.transcript_lines)

    def _flush_new_lines() -> None:
        nonlocal printed_count
        if len(controller.transcript_lines) > printed_count:
            for line in controller.transcript_lines[printed_count:]:
                print(render_markdown_for_terminal(line), file=out, flush=True)
            printed_count = len(controller.transcript_lines)

    prompt_session: Any = None
    if input_stream is None and sys.stdin.isatty():
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.completion import WordCompleter
            from prompt_toolkit.history import FileHistory

            prompt_session = PromptSession(
                history=FileHistory(str(ws_ctx.averqel_home / "tui_history.txt")),
                completer=WordCompleter([cmd for cmd, _ in SLASH_COMMANDS], ignore_case=True),
            )
        except Exception:
            prompt_session = None

    while True:
        try:
            if prompt_session is not None:
                raw = prompt_session.prompt("◈ > ")
            else:
                print("◈ > ", end="", file=out, flush=True)
                raw = inp.readline()
                if raw == "":
                    break
        except (EOFError, KeyboardInterrupt):
            break

        text = raw.strip()
        if not text:
            continue

        if text.startswith("/"):
            cmd = text.split(None, 1)[0].lower()
            if cmd == "/resume" and controller.conversation_id:
                _run_sync_turn(controller, "", out=out, resume_from_checkpoint=True)
                continue
            if cmd == "/approve" and controller.pending_approval and controller.conversation_id:
                approval_id = str(controller.pending_approval.get("approval_id") or "")
                controller.pending_approval = None
                _run_sync_turn(
                    controller,
                    "",
                    out=out,
                    resume_approval_id=approval_id,
                    approval_decision="approved",
                )
                continue
            if cmd == "/deny" and controller.pending_approval and controller.conversation_id:
                approval_id = str(controller.pending_approval.get("approval_id") or "")
                controller.pending_approval = None
                _run_sync_turn(
                    controller,
                    "",
                    out=out,
                    resume_approval_id=approval_id,
                    approval_decision="denied",
                )
                continue
            if cmd == "/clear":
                print("\033[2J\033[H", end="", file=out, flush=True)
                continue

            result = controller._handle_slash_command(text)
            _flush_new_lines()
            if result == "quit":
                break
            continue

        _run_sync_turn(controller, text, out=out)

    return 0
