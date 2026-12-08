"""Full-screen interactive Terminal TUI for DeepSpace.

Auto-detects the terminal's current working directory (or explicit path) as
the active workspace (including Git branch/worktree detection) while keeping
all DeepSpace state, checkpoints, and snapshots under ``get_averqel_home()``.
"""

from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.averqel_home import get_averqel_home
from app.deepspace.cli.client import DeepSpaceApiClient, DeepSpaceApiError
from app.deepspace.cli.terminal_render import render_markdown_for_terminal

SLASH_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/help", "Show all slash commands and shortcuts"),
    ("/new", "Start a new DeepSpace session in this workspace"),
    ("/sessions", "List recent DeepSpace sessions"),
    ("/open", "Switch to a session by number or ID (/open 1)"),
    ("/workspace", "Show or switch workspace directory (/workspace /path)"),
    ("/handoff", "Hand off session to a Git worktree branch or directory"),
    ("/revert", "Time-machine revert to a message snapshot (/revert [idx])"),
    ("/resume", "Resume interrupted turn from crash-recovery checkpoint"),
    ("/approve", "Approve pending tool execution"),
    ("/deny", "Deny pending tool execution"),
    ("/stop", "Cancel the currently streaming turn"),
    ("/btw", "Ask an ephemeral side question without polluting main history"),
    ("/clear", "Clear terminal transcript view"),
    ("/quit", "Exit DeepSpace TUI"),
)


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    cwd: Path
    workspace_root: Path
    name: str
    is_git: bool
    branch: str | None
    averqel_home: Path


def detect_workspace_context(target_path: str | Path | None = None) -> WorkspaceContext:
    """Detect active workspace directory and Git branch without touching workspace files."""
    raw = Path(target_path) if target_path is not None else Path.cwd()
    cwd = raw.expanduser().resolve()
    if not cwd.exists():
        cwd = Path.cwd().resolve()

    is_git = False
    branch: str | None = None
    workspace_root = cwd

    try:
        top = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if top.returncode == 0 and top.stdout.strip():
            is_git = True
            workspace_root = Path(top.stdout.strip()).resolve()
            br = subprocess.run(
                ["git", "-C", str(cwd), "branch", "--show-current"],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if br.returncode == 0 and br.stdout.strip():
                branch = br.stdout.strip()
            else:
                head = subprocess.run(
                    ["git", "-C", str(cwd), "rev-parse", "--abbrev-ref", "HEAD"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                if head.returncode == 0 and head.stdout.strip():
                    branch = head.stdout.strip()
    except OSError:
        pass

    return WorkspaceContext(
        cwd=cwd,
        workspace_root=workspace_root,
        name=workspace_root.name or "workspace",
        is_git=is_git,
        branch=branch,
        averqel_home=Path(get_averqel_home()),
    )


class DeepSpaceTuiController:
    """Stateful controller driving DeepSpace TUI operations and SSE streaming."""

    def __init__(
        self,
        *,
        client: DeepSpaceApiClient,
        workspace: WorkspaceContext,
        on_update: Any = None,
    ) -> None:
        self.client = client
        self.workspace = workspace
        self.on_update = on_update

        self.conversation_id: str | None = None
        self.conversation_title: str = "New Session"
        self.status: str = "IDLE"
        self.resumable_checkpoint: dict[str, Any] | None = None
        self.pending_approval: dict[str, Any] | None = None
        self.transcript_lines: list[str] = []
        self.recent_sessions: list[dict[str, Any]] = []
        self.session_messages: list[dict[str, Any]] = []
        self.streaming = False

    def _notify(self) -> None:
        if callable(self.on_update):
            self.on_update()

    def append_line(self, line: str) -> None:
        self.transcript_lines.append(line)
        self._notify()

    def initialize(self) -> None:
        """Bind current directory as workspace and load or create a session."""
        self.append_line(
            f"◈ DeepSpace Terminal · Workspace: {self.workspace.workspace_root}"
            + (f" (git:{self.workspace.branch})" if self.workspace.branch else "")
        )
        self.append_line(f"  App data & checkpoints: {self.workspace.averqel_home}")
        try:
            raw_chats = self.client.list_chats()
            items = raw_chats.get("items") if isinstance(raw_chats, dict) else raw_chats
            self.recent_sessions = list(items) if isinstance(items, list) else []
            self._ensure_conversation_for_workspace()
        except DeepSpaceApiError as exc:
            self.status = "OFFLINE"
            self.append_line(
                f"⚠ Backend unreachable ({exc.message}). Start Kinesis backend or set AKS_API_URL / AKS_API_TOKEN."
            )
        self._notify()

    def _ensure_conversation_for_workspace(self) -> None:
        ws_id: str | None = None
        try:
            ws = self.client.create_workspace(
                name=self.workspace.name,
                path=str(self.workspace.workspace_root),
            )
            ws_id = str(ws.get("id") or "")
        except DeepSpaceApiError:
            ws_id = None

        if ws_id:
            matching = [
                s for s in self.recent_sessions if str(s.get("workspace_id") or "") == ws_id
            ]
        else:
            matching = []

        if matching:
            first = matching[0]
            self.conversation_id = str(first.get("id") or "")
            self.conversation_title = str(first.get("title") or self.workspace.name)
        elif not ws_id and self.recent_sessions:
            first = self.recent_sessions[0]
            self.conversation_id = str(first.get("id") or "")
            self.conversation_title = str(first.get("title") or "DeepSpace Session")
        else:
            created = self.client.create_chat(title=f"{self.workspace.name}")
            self.conversation_id = str(created.get("id") or "")
            self.conversation_title = str(created.get("title") or self.workspace.name)

        if self.conversation_id and ws_id:
            try:
                self.client.set_conversation_workspace(self.conversation_id, ws_id)
            except DeepSpaceApiError:
                pass

        if self.conversation_id:
            self._load_recovery_and_history()

    def _load_recovery_and_history(self) -> None:
        if not self.conversation_id:
            return
        try:
            history = self.client.get_chat(self.conversation_id)
            msgs = history.get("messages") or []
            if isinstance(msgs, list):
                self.session_messages = msgs
                for msg in msgs[-10:]:
                    if not isinstance(msg, dict):
                        continue
                    role = str(msg.get("role") or "assistant")
                    content = str(msg.get("content") or "").strip()
                    if not content:
                        continue
                    prefix = "YOU" if role == "user" else "DEEPSPACE"
                    self.transcript_lines.append(f"\n[{prefix}] {content}")
        except DeepSpaceApiError:
            pass

        try:
            rec = self.client.get_recovery_state(self.conversation_id)
            if rec.get("resumable") and isinstance(rec.get("claim"), dict):
                cp: dict[str, Any] = rec["claim"]
                self.resumable_checkpoint = cp
                self.status = "RESUMABLE"
                self.append_line(
                    f"\n↺ Crash-recovery checkpoint found (turn {cp.get('turn_number')}, "
                    f"step {cp.get('round_index')}). Type /resume or press Ctrl+R to continue."
                )
        except DeepSpaceApiError:
            pass

    def handle_input(self, raw_text: str) -> str | None:
        """Handle a prompt or slash command. Returns 'quit' when user exits."""
        text = raw_text.strip()
        if not text:
            return None

        if text.startswith("/"):
            return self._handle_slash_command(text)

        self._start_turn_thread(text, resume_from_checkpoint=False)
        return None

    def _handle_slash_command(self, text: str) -> str | None:
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"/quit", "/exit", "/q"}:
            return "quit"

        if cmd == "/clear":
            self.transcript_lines = []
            self._notify()
            return None

        if cmd == "/help":
            self.append_line("\nAvailable commands:")
            for name, desc in SLASH_COMMANDS:
                self.append_line(f"  {name:<12} {desc}")
            return None

        if cmd == "/new":
            title = arg or f"{self.workspace.name} Session"
            try:
                created = self.client.create_chat(title=title)
                self.conversation_id = str(created.get("id") or "")
                self.conversation_title = str(created.get("title") or title)
                self.resumable_checkpoint = None
                self.status = "IDLE"
                try:
                    ws = self.client.create_workspace(
                        name=self.workspace.name,
                        path=str(self.workspace.workspace_root),
                    )
                    if ws.get("id"):
                        self.client.set_conversation_workspace(self.conversation_id, str(ws["id"]))
                except DeepSpaceApiError:
                    pass
                self.append_line(
                    f"\n✦ Started new session: {self.conversation_title} ({self.conversation_id})"
                )
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ Could not create session: {exc.message}")
            return None

        if cmd == "/sessions":
            try:
                raw_chats = self.client.list_chats()
                items = raw_chats.get("items") if isinstance(raw_chats, dict) else raw_chats
                self.recent_sessions = list(items) if isinstance(items, list) else []
                self.append_line("\nRecent DeepSpace sessions:")
                for idx, item in enumerate(self.recent_sessions[:12], start=1):
                    mark = "*" if str(item.get("id")) == self.conversation_id else " "
                    self.append_line(
                        f"  {mark} {idx}. {item.get('title') or 'Untitled'} ({item.get('id')})"
                    )
                self.append_line("  Use /open <number> to switch.")
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ Failed to list sessions: {exc.message}")
            return None

        if cmd == "/open":
            if not arg:
                self.append_line("\nUsage: /open <number|conversation_id>")
                return None
            target_id = arg
            if arg.isdigit():
                idx = int(arg) - 1
                if 0 <= idx < len(self.recent_sessions):
                    target_id = str(self.recent_sessions[idx].get("id") or "")
            self.conversation_id = target_id
            self.transcript_lines = []
            self.resumable_checkpoint = None
            self.status = "IDLE"
            self._load_recovery_and_history()
            return None

        if cmd == "/workspace":
            if not arg:
                self.append_line(
                    f"\nActive workspace: {self.workspace.workspace_root}"
                    + (f" (git:{self.workspace.branch})" if self.workspace.branch else "")
                )
                return None
            self.workspace = detect_workspace_context(arg)
            if self.conversation_id:
                try:
                    ws = self.client.create_workspace(
                        name=self.workspace.name,
                        path=str(self.workspace.workspace_root),
                    )
                    if ws.get("id"):
                        self.client.set_conversation_workspace(self.conversation_id, str(ws["id"]))
                except DeepSpaceApiError as exc:
                    self.append_line(f"\n✖ Workspace bind error: {exc.message}")
                    return None
            self.append_line(f"\n◈ Switched workspace to: {self.workspace.workspace_root}")
            return None

        if cmd == "/handoff":
            if not self.conversation_id:
                self.append_line("\n✖ No active conversation to hand off.")
                return None
            if not arg:
                self.append_line("\nUsage: /handoff <branch-name-or-directory-path>")
                return None
            is_dir = arg.startswith("/") or arg.startswith("~") or arg.startswith(".")
            payload = (
                {"mode": "directory", "target_path": str(Path(arg).expanduser().resolve())}
                if is_dir
                else {"mode": "worktree", "branch_name": arg}
            )
            try:
                res = self.client.handoff(self.conversation_id, payload)
                new_path = str(res.get("workspace_path") or "")
                if new_path:
                    self.workspace = detect_workspace_context(new_path)
                self.append_line(
                    f"\n⇄ Handed off to {res.get('workspace_name')} ({new_path})"
                    + (f" on branch {res.get('branch')}" if res.get("branch") else "")
                )
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ Handoff failed: {exc.message}")
            return None

        if cmd == "/revert":
            if not self.conversation_id:
                self.append_line("\n✖ No active conversation.")
                return None
            target_msg_id = arg
            if not target_msg_id and self.session_messages:
                target_msg_id = str(self.session_messages[-1].get("id") or "")
            if not target_msg_id:
                self.append_line("\n✖ Specify a message ID: /revert <message_id>")
                return None
            try:
                res = self.client.apply_revert(
                    self.conversation_id,
                    message_id=target_msg_id,
                    rewind_messages=False,
                )
                restored = len(res.get("restored_files") or [])
                removed = len(res.get("removed_files") or [])
                self.append_line(
                    f"\n↺ Time-machine revert applied: {restored} restored, {removed} removed."
                )
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ Revert failed: {exc.message}")
            return None

        if cmd == "/stop":
            if self.conversation_id and self.streaming:
                try:
                    self.client.cancel_turn(self.conversation_id)
                    self.append_line("\n⏹ Requested stop for active turn.")
                except DeepSpaceApiError as exc:
                    self.append_line(f"\n✖ Could not stop turn: {exc.message}")
            else:
                self.append_line("\nNo active streaming turn.")
            return None

        if cmd == "/resume":
            if not self.conversation_id:
                self.append_line("\n✖ No active conversation to resume.")
                return None
            self._start_turn_thread("", resume_from_checkpoint=True)
            return None

        if cmd == "/approve" and self.pending_approval and self.conversation_id:
            approval_id = str(self.pending_approval.get("approval_id") or "")
            self.pending_approval = None
            self._start_turn_thread(
                "", resume_approval_id=approval_id, approval_decision="approved"
            )
            return None

        if cmd == "/deny" and self.pending_approval and self.conversation_id:
            approval_id = str(self.pending_approval.get("approval_id") or "")
            self.pending_approval = None
            self._start_turn_thread("", resume_approval_id=approval_id, approval_decision="denied")
            return None

        if cmd == "/btw":
            if not arg:
                self.append_line("\nUsage: /btw <side question>")
                return None
            if not self.conversation_id:
                try:
                    self._ensure_conversation_for_workspace()
                except DeepSpaceApiError as exc:
                    self.append_line(f"\n✖ Could not initialize session: {exc.message}")
                    return None
            if not self.conversation_id:
                return None
            try:
                res = self.client.ask_btw(self.conversation_id, question=arg)
                answer = render_markdown_for_terminal(str(res.get("answer") or ""))
                self.append_line(f"\n[BTW] {arg}")
                self.append_line(f"[BTW ANSWER] {answer or '(no answer)'}")
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ BTW failed: {exc.message}")
            return None

        self.append_line(f"\nUnknown command '{cmd}'. Type /help for commands.")
        return None

    def _start_turn_thread(
        self,
        prompt: str,
        *,
        resume_from_checkpoint: bool = False,
        resume_approval_id: str | None = None,
        approval_decision: str | None = None,
    ) -> None:
        if self.streaming:
            self.append_line("\n⏳ A turn is already streaming...")
            return
        if not self.conversation_id:
            try:
                self._ensure_conversation_for_workspace()
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ Could not initialize session: {exc.message}")
                return
        if not self.conversation_id:
            return

        if prompt:
            self.append_line(f"\n[YOU] {prompt}")
        elif resume_from_checkpoint:
            self.append_line("\n[RESUMING FROM CHECKPOINT]")

        self.resumable_checkpoint = None
        self.streaming = True
        self.status = "STREAMING"
        self.append_line("[DEEPSPACE] ")
        assistant_line_idx = len(self.transcript_lines) - 1

        def _worker() -> None:
            try:
                events = self.client.stream_turn(
                    conversation_id=self.conversation_id or "",
                    message=prompt,
                    resume_from_checkpoint=resume_from_checkpoint,
                    resume_approval_id=resume_approval_id,
                    approval_decision=approval_decision,
                )
                for event, data in events:
                    if event == "delta":
                        chunk = data.get("text")
                        if isinstance(chunk, str):
                            self.transcript_lines[assistant_line_idx] += chunk
                            self._notify()
                    elif event == "replace":
                        rep = data.get("content")
                        if isinstance(rep, str):
                            rendered = render_markdown_for_terminal(rep)
                            self.transcript_lines[assistant_line_idx] = f"[DEEPSPACE] {rendered}"
                            self._notify()
                    elif event == "tool_start":
                        tool = data.get("tool_name") or data.get("name") or "tool"
                        self.append_line(f"  ⚙ Running {tool}...")
                    elif event == "tool_result":
                        tool = data.get("tool_name") or data.get("name") or "tool"
                        self.append_line(f"  ✓ {tool} completed")
                    elif event == "approval_required":
                        self.pending_approval = data
                        tool = data.get("tool_name") or "action"
                        self.append_line(
                            f"\n⚠ Approval required for '{tool}'. Type /approve or /deny."
                        )
                    elif event == "error":
                        msg = data.get("message") or "Turn failed"
                        self.append_line(f"\n✖ Error: {msg}")
                    elif event == "done":
                        raw_line = self.transcript_lines[assistant_line_idx]
                        if raw_line.startswith("[DEEPSPACE] "):
                            body = raw_line[len("[DEEPSPACE] ") :]
                            rendered = render_markdown_for_terminal(body)
                            if rendered != body:
                                self.transcript_lines[assistant_line_idx] = (
                                    f"[DEEPSPACE] {rendered}"
                                )
                                self._notify()
            except DeepSpaceApiError as exc:
                self.append_line(f"\n✖ {exc.message}")
            finally:
                self.streaming = False
                self.status = "IDLE"
                self._notify()

        threading.Thread(target=_worker, daemon=True).start()


def run_deepspace_tui(
    target_path: str | None = None,
    *,
    client: DeepSpaceApiClient | None = None,
) -> int:
    """Launch the full-screen interactive DeepSpace Terminal TUI."""
    from prompt_toolkit import Application
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.formatted_text import AnyFormattedText
    from prompt_toolkit.history import FileHistory
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import HSplit, Layout, Window
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.styles import Style
    from prompt_toolkit.widgets import TextArea

    ws_ctx = detect_workspace_context(target_path)
    api_client = client or DeepSpaceApiClient()
    controller = DeepSpaceTuiController(client=api_client, workspace=ws_ctx)

    completer = WordCompleter([cmd for cmd, _ in SLASH_COMMANDS], ignore_case=True)

    output_area = TextArea(
        text="",
        read_only=True,
        scrollbar=True,
        wrap_lines=True,
        focusable=True,
        style="class:transcript",
    )

    ws_ctx.averqel_home.mkdir(parents=True, exist_ok=True)
    prompt_history = FileHistory(str(ws_ctx.averqel_home / "tui_history.txt"))

    input_area = TextArea(
        height=3,
        prompt="◈ > ",
        multiline=False,
        wrap_lines=True,
        history=prompt_history,
        completer=completer,
        style="class:composer",
    )

    def _header_text() -> AnyFormattedText:
        branch = f" (git:{controller.workspace.branch})" if controller.workspace.branch else ""
        return [
            ("class:header-brand", " ◈ DEEPSPACE "),
            ("class:header-sep", " │ "),
            ("class:header-ws", f"{controller.workspace.workspace_root}{branch}"),
            ("class:header-sep", " │ "),
            ("class:header-session", f"{controller.conversation_title} "),
            ("class:header-status", f"[{controller.status}] "),
        ]

    def _hints_text() -> AnyFormattedText:
        return [
            (
                "class:hints",
                " Enter: Send · /help: Commands · Ctrl+N: New · Ctrl+R: Resume · Ctrl+L: Sessions · Ctrl+C: Quit ",
            )
        ]

    header_bar = Window(FormattedTextControl(_header_text), height=1, style="class:header")
    hints_bar = Window(FormattedTextControl(_hints_text), height=1, style="class:hints-bar")

    kb = KeyBindings()

    @kb.add("c-c")
    @kb.add("c-q")
    def _exit_app(event: Any) -> None:
        event.app.exit(result=0)

    @kb.add("c-n")
    def _new_session(event: Any) -> None:
        del event
        controller.handle_input("/new")

    @kb.add("c-r")
    def _resume_session(event: Any) -> None:
        del event
        controller.handle_input("/resume")

    @kb.add("c-l")
    def _list_sessions(event: Any) -> None:
        del event
        controller.handle_input("/sessions")

    @kb.add("escape")
    def _stop_stream(event: Any) -> None:
        del event
        if controller.streaming:
            controller.handle_input("/stop")

    def _on_accept(buffer: Any) -> bool:
        text = buffer.text
        res = controller.handle_input(text)
        if res == "quit":
            app.exit(result=0)
        return False

    input_area.accept_handler = _on_accept

    style = Style.from_dict(
        {
            "header": "bg:#051411 #d1fae5",
            "header-brand": "bold bg:#064e3b #34d399",
            "header-sep": "#134e4a",
            "header-ws": "#5eead4",
            "header-session": "#e2e8f0",
            "header-status": "bold #10b981",
            "transcript": "bg:#030712 #e2e8f0",
            "composer": "bg:#0a111a #f8fafc",
            "hints-bar": "bg:#061018 #64748b",
            "hints": "#94a3b8",
        }
    )

    root_container = HSplit(
        [
            header_bar,
            output_area,
            hints_bar,
            input_area,
        ]
    )

    app: Application[int] = Application(
        layout=Layout(root_container, focused_element=input_area),
        key_bindings=kb,
        style=style,
        full_screen=True,
        mouse_support=True,
    )

    def _refresh() -> None:
        output_area.text = "\n".join(controller.transcript_lines)
        output_area.buffer.cursor_position = len(output_area.text)
        app.invalidate()

    controller.on_update = _refresh
    controller.initialize()
    _refresh()

    if os.environ.get("DEEPSPACE_TUI_HEADLESS_TEST") == "1":
        return 0

    return int(app.run() or 0)
