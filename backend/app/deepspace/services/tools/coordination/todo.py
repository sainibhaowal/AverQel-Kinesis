"""Todo/task plan tool for DeepSpace.

Manages the conversation's task plan with two input shapes:
1. Harness-compatible whole-list snapshot (todos)
2. Durable ledger operations (replace/read/update/check)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    array_property,
    define_native_tool,
    string_property,
)

# ============================================================
# Argument Models
# ============================================================


class HarnessTodoItem(ToolArguments):
    """One entry in the Harness-compatible whole-list todo snapshot."""

    content: str = Field(min_length=1, max_length=1_000)
    status: Literal["pending", "in_progress", "completed"]


class TodoWriteArguments(ToolArguments):
    """The todo_write tool with two accepted input shapes."""

    operation: Literal["replace", "read", "update", "check"] | None = None
    tasks: list[dict[str, Any]] | None = Field(default=None, min_length=1, max_length=40)
    todos: list[HarnessTodoItem] | None = Field(default=None, min_length=1, max_length=40)
    task_id: str | None = Field(default=None, min_length=1, max_length=120)
    status: Literal["pending", "in_progress", "completed", "blocked", "failed"] | None = None
    evidence: str | None = Field(default=None, max_length=1_000)

    @field_validator("tasks", mode="before")
    @classmethod
    def _coerce_task_entries(cls, value: Any) -> Any:
        """Normalize structured or key=value string task entries into task dicts."""
        if not isinstance(value, list):
            return value
        normalized: list[Any] = []
        for item in value:
            if isinstance(item, dict):
                entry = dict(item)
            elif isinstance(item, str) and "=" in item:
                entry = {}
                for part in item.split(";"):
                    if "=" not in part:
                        continue
                    k, v = part.split("=", 1)
                    key = k.strip()
                    val = v.strip()
                    if not key:
                        continue
                    if key == "dependencies":
                        if val.lower() in {"", "none", "[]"}:
                            entry[key] = []
                        else:
                            entry[key] = [d.strip() for d in val.split(",") if d.strip()]
                    else:
                        entry[key] = val
            else:
                normalized.append(item)
                continue
            if "content" not in entry and isinstance(entry.get("task"), str):
                entry["content"] = entry["task"]
            deps = entry.get("dependencies")
            if isinstance(deps, str):
                entry["dependencies"] = (
                    []
                    if deps.strip().lower() in {"", "none", "[]"}
                    else [d.strip() for d in deps.split(",") if d.strip()]
                )
            normalized.append(entry)
        return normalized

    @model_validator(mode="after")
    def validate_operation(self) -> TodoWriteArguments:
        if self.todos is not None:
            if self.tasks is not None or (
                self.operation is not None and self.operation != "replace"
            ):
                raise ValueError(
                    "todo_write accepts either a todos list (with optional operation='replace') "
                    "or a ledger operation, not both"
                )
            contents = [item.content.strip() for item in self.todos]
            if len(contents) != len(set(contents)):
                raise ValueError("todos must not repeat a content line")
            return self

        if self.operation is None:
            raise ValueError("todo_write requires either a todos list or an operation")
        if self.operation in ("read", "check"):
            return self
        if self.operation == "update":
            if not self.task_id or not self.status:
                raise ValueError("todo_write(update) requires task_id and status")
            if (
                self.status in {"completed", "blocked", "failed"}
                and not str(self.evidence or "").strip()
            ):
                raise ValueError("terminal todo_write(update) requires evidence")
            return self
        if not self.tasks:
            raise ValueError("todo_write(replace) requires a tasks array")
        if len(self.tasks) <= 1:
            return self

        task_ids = [str(task.get("id", "")).strip() for task in self.tasks]
        if not all(task_ids):
            raise ValueError("multi-step plans require an id for every task")
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("multi-step plans require unique task ids")
        for task, task_id in zip(self.tasks, task_ids, strict=True):
            if not str(task.get("success_criteria", "")).strip():
                raise ValueError(f"task {task_id!r} requires success_criteria")
            if not str(task.get("verification", "")).strip():
                raise ValueError(f"task {task_id!r} requires verification")
            dependencies = [
                str(item).strip() for item in (task.get("dependencies") or []) if str(item).strip()
            ]
            if task_id in dependencies:
                raise ValueError(f"task {task_id!r} cannot depend on itself")
            unknown = [item for item in dependencies if item not in task_ids]
            if unknown:
                raise ValueError(f"task {task_id!r} has unknown dependencies")

        dependencies_by_task = {
            task_id: [
                str(item).strip() for item in (task.get("dependencies") or []) if str(item).strip()
            ]
            for task, task_id in zip(self.tasks, task_ids, strict=True)
        }
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visited:
                return
            if task_id in visiting:
                raise ValueError("task dependencies contain a cycle")
            visiting.add(task_id)
            for dependency in dependencies_by_task[task_id]:
                visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in task_ids:
            visit(task_id)
        return self


# ============================================================
# Handler
# ============================================================


async def _todo_write(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Manage the conversation's task plan."""
    from app.deepspace.services.context.execution.task_loop import DeepSpaceTaskLoopStore

    db = context.db
    if db is None:
        return {
            "status": "error",
            "error_code": "NO_DATABASE",
            "message": "Task store requires database session",
        }

    task_store = getattr(context, "task_store", None)
    if task_store is None:
        task_store = DeepSpaceTaskLoopStore(db)
    scope = {
        "tenant_id": context.auth.tenant_id,
        "user_id": context.auth.user_id,
        "conversation_id": context.conversation_id,
    }
    allow_parallel = bool(
        getattr(context.settings, "deepspace_todo_allow_parallel_in_progress", True)
    )
    operation = arguments.get("operation")

    try:
        if arguments.get("todos") is not None:
            # Harness whole-list form
            todos = [
                {
                    "content": (
                        item.content if isinstance(item, HarnessTodoItem) else str(item["content"])
                    ),
                    "status": (
                        item.status if isinstance(item, HarnessTodoItem) else str(item["status"])
                    ),
                }
                for item in arguments["todos"]
            ]
            task_store.replace_tasks(
                **scope, tasks=todos, allow_parallel_in_progress=allow_parallel
            )
            pending = sum(1 for item in todos if item["status"] == "pending")
            in_progress = sum(1 for item in todos if item["status"] == "in_progress")
            completed = sum(1 for item in todos if item["status"] == "completed")
            return {
                "status": "ok",
                "count": len(todos),
                "pending": pending,
                "in_progress": in_progress,
                "completed": completed,
                "todos": todos,
                "summary": (
                    f"Updated todo list: {pending} pending, "
                    f"{in_progress} in progress, {completed} completed."
                ),
            }

        if operation == "replace":
            tasks = arguments["tasks"]
            saved = task_store.replace_tasks(
                **scope,
                tasks=tasks,
                allow_parallel_in_progress=allow_parallel,
            )
            return {"status": "ok", "count": len(tasks), "tasks": saved}

        if operation == "read":
            plan = task_store.read_tasks(**scope)
            return {"status": "ok", "plan": plan, "tasks": plan}

        if operation == "update":
            task_id = arguments["task_id"]
            status = arguments["status"]
            evidence = arguments.get("evidence", "")
            task_store.mark_task(
                **scope,
                task_id=task_id,
                status=status,
                evidence=evidence,
                allow_parallel_in_progress=allow_parallel,
            )
            updated_tasks = task_store.read_tasks(**scope)
            return {"status": "ok", "task_id": task_id, "tasks": updated_tasks}

        if operation == "check":
            return {"status": "ok", **task_store.check_tasks(**scope)}

        return {
            "status": "error",
            "error_code": "INVALID_OPERATION",
            "message": f"Unknown operation: {operation}",
        }

    except Exception as e:
        return {"status": "error", "error_code": "TODO_WRITE_FAILED", "message": str(e)}


# ============================================================
# Tool Spec
# ============================================================

TODO_WRITE_TOOL = define_native_tool(
    name="todo_write",
    description=(
        "Manage the conversation's task plan. Supply a todos list to replace the visible plan "
        "with the Harness-compatible whole-list snapshot; each item is {content, status} with "
        "status pending, in_progress, or completed. Use the durable ledger operations instead "
        "when the plan needs ids, dependencies, and evidence: replace creates or edits the "
        "ordered plan, read retrieves tasks, update starts or marks one task with evidence, "
        "and check verifies dependencies, blockers, and completion. Multi-step replacement "
        "plans need task ids, success criteria, verification, and real dependencies."
    ),
    properties={
        "operation": string_property(
            "The ledger operation to perform.",
            enum=["replace", "read", "update", "check"],
        ),
        "tasks": array_property(
            "Full task list of task objects for durable ledger replace operation.",
            item_type="object",
            max_items=40,
            item_schema={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "Unique task ID."},
                    "content": {"type": "string", "description": "Short task description."},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "in_progress", "completed", "blocked", "failed"],
                    },
                    "success_criteria": {
                        "type": "string",
                        "description": "Concrete completion criteria.",
                    },
                    "verification": {
                        "type": "string",
                        "description": "How completion will be verified.",
                    },
                    "dependencies": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "IDs of prerequisite tasks.",
                    },
                },
                "required": ["id", "content", "success_criteria", "verification"],
            },
        ),
        "todos": array_property(
            "Whole-list replacement plan (Harness format). Preferred for fast task tracking.",
            item_type="object",
            max_items=40,
            item_schema={
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Short imperative task line."},
                    "status": {
                        "type": "string",
                        "enum": ["pending", "in_progress", "completed"],
                    },
                },
                "required": ["content", "status"],
            },
        ),
        "task_id": string_property("Task ID for update operation.", max_length=120),
        "status": string_property(
            "Task status for update operation.",
            enum=["pending", "in_progress", "completed", "blocked", "failed"],
        ),
        "evidence": string_property("Completion evidence for terminal status.", max_length=1_000),
    },
    required=[],
    arguments_model=TodoWriteArguments,
    mode="write",
    handler=_todo_write,
)

TODO_TOOLS: list[NativeToolSpec] = [TODO_WRITE_TOOL]

__all__ = ["TODO_TOOLS", "TODO_WRITE_TOOL", "TodoWriteArguments", "HarnessTodoItem", "_todo_write"]
