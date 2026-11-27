import asyncio
from collections.abc import Awaitable
from typing import TypeVar

from ai_kuznica.agent.runs.domain import CancellationToken, RunCancelled

T = TypeVar("T")


async def await_or_cancel(
    awaitable: Awaitable[T], token: CancellationToken | None
) -> T:
    if token is not None:
        token.checkpoint()
    task = asyncio.create_task(awaitable)
    try:
        while not task.done():
            if token is not None and token.is_cancelled():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise RunCancelled
            await asyncio.wait({task}, timeout=0.05)
        if token is not None:
            token.checkpoint()
        return task.result()
    except BaseException:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        raise
