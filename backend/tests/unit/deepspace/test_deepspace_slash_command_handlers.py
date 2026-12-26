from __future__ import annotations

import uuid

import pytest

from app.deepspace.services.plugins.slash_commands import (
    FunctionSlashCommand,
    SlashCommandArg,
    SlashCommandContext,
    SlashCommandResult,
)

pytestmark = pytest.mark.unit_no_db


def _context() -> SlashCommandContext:
    return SlashCommandContext(
        conversation_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        raw_input="/example",
        command="example",
        args=[SlashCommandArg(name="arg0", value="value")],
        kwargs={},
    )


@pytest.mark.asyncio
async def test_function_slash_command_accepts_sync_and_async_handlers() -> None:
    sync_command = FunctionSlashCommand(
        name="sync",
        func=lambda context: SlashCommandResult(
            success=True,
            message=context.args[0].value,
        ),
    )

    async def async_handler(context: SlashCommandContext) -> SlashCommandResult:
        return SlashCommandResult(success=True, message=context.args[0].value)

    async_command = FunctionSlashCommand(name="async", func=async_handler)

    assert (await sync_command.execute(_context())).message == "value"
    assert (await async_command.execute(_context())).message == "value"


@pytest.mark.asyncio
async def test_slash_registry_accepts_long_prompts_aliases_and_returns_errors_safely() -> None:
    from app.deepspace.services.plugins.slash_commands import (
        SlashCommandConfig,
        SlashCommandRegistry,
    )

    registry = SlashCommandRegistry(SlashCommandConfig())

    # Default max_args=500 allows long prompts without crashing
    long_feedback = "/feedback good " + " ".join(f"word{i}" for i in range(40))
    res = await registry.execute(long_feedback, _context())
    assert res.success is True

    # Aliases ? and perm resolve cleanly
    help_res = await registry.execute("/?", _context())
    assert help_res.success is True
    perm_res = await registry.execute("/perm auto", _context())
    assert perm_res.success is True

    # Parser ValueError (e.g. > max_args on a tiny config) returns success=False instead of raising
    tiny = SlashCommandRegistry(SlashCommandConfig(max_args=2))
    err_res = await tiny.execute("/feedback good a b c", _context())
    assert err_res.success is False
    assert "Too many arguments" in err_res.message
