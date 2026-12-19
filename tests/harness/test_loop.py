import asyncio
import logging

import pytest

from coliziune.harness import loop


class _ProactorBasePipeTransport:
    def _call_connection_lost(self, exc: object) -> None:
        raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")


async def _callbacks(*callbacks) -> str:
    running = asyncio.get_running_loop()
    for callback in callbacks:
        running.call_soon(callback, None)
    await asyncio.sleep(0.01)
    return "done"


def test_a_reset_socket_on_close_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger="asyncio"):
        assert loop.run(_callbacks(_ProactorBasePipeTransport()._call_connection_lost)) == "done"
    assert caplog.records == []


def test_other_callback_errors_are_still_logged(caplog: pytest.LogCaptureFixture) -> None:
    def broken(_: object) -> None:
        raise ConnectionResetError("elsewhere")

    with caplog.at_level(logging.ERROR, logger="asyncio"):
        loop.run(_callbacks(broken))
    assert any("Exception in callback" in r.getMessage() for r in caplog.records)
