"""`asyncio.run` for the command line, without a harmless Windows traceback at the end.

On Windows the Proactor event loop shuts down each socket it closes. When the server already closed a
keep-alive connection (the model server or the MCP tool server), `socket.shutdown` raises
ConnectionResetError inside `_call_connection_lost`, and asyncio logs it as "Exception in callback" with a
traceback although nothing failed (https://github.com/python/cpython/issues/83413). Only that error, in
that callback, is silenced; everything else still reaches asyncio's default handler.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any


def is_reset_on_close(context: dict[str, Any]) -> bool:
    """Whether an asyncio error is the reset socket of a connection being closed."""
    return isinstance(context.get("exception"), ConnectionResetError) and "_call_connection_lost" in repr(
        context.get("handle")
    )


def _handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    if not is_reset_on_close(context):
        loop.default_exception_handler(context)


async def _quietly[T](coro: Coroutine[Any, Any, T]) -> T:
    asyncio.get_running_loop().set_exception_handler(_handler)
    return await coro


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run a coroutine to completion in a new event loop, like `asyncio.run`."""
    return asyncio.run(_quietly(coro))
