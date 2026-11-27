import asyncio

import pytest

from ai_kuznica.agent.runs.application.cancellation import await_or_cancel
from ai_kuznica.agent.runs.domain import CancellationToken, RunCancelled

pytestmark = pytest.mark.unit


def test_cancellation_token_stops_at_cooperative_checkpoint() -> None:
    token = CancellationToken()
    token.cancel()

    with pytest.raises(RunCancelled):
        token.checkpoint()


def test_cancelled_provider_task_is_closed() -> None:
    token = CancellationToken()
    closed = False

    async def provider_request() -> None:
        nonlocal closed
        try:
            await asyncio.sleep(10)
        finally:
            closed = True

    async def cancel_soon() -> None:
        await asyncio.sleep(0.05)
        token.cancel()

    async def run() -> None:
        cancel_task = asyncio.create_task(cancel_soon())
        with pytest.raises(RunCancelled):
            await await_or_cancel(provider_request(), token)
        await cancel_task

    asyncio.run(run())
    assert closed
