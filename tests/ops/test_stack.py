import sys
import time

import pytest

from coliziune.ops.stack import Service, Stack, StackError, names_width, plan, port_free, prefixed, url_port


def test_url_port():
    assert url_port("http://127.0.0.1:8765/mcp") == ("127.0.0.1", 8765)
    assert url_port("https://example.org/x") == ("example.org", 443)
    with pytest.raises(ValueError):
        url_port("127.0.0.1:8765")


def test_plan_starts_the_tool_server_where_tools_url_points():
    [tools, api] = plan(tools_url="http://127.0.0.1:8775/mcp", api_port=8001)
    assert tools.args == ("tools", "serve", "--http", "8775") and tools.port == ("127.0.0.1", 8775)
    assert api.args == ("api", "serve", "--host", "127.0.0.1", "--port", "8001")
    assert api.url == "http://127.0.0.1:8001/api/v1/docs"


def test_plan_with_worker_and_tunnel():
    services = plan(
        tools_url="http://127.0.0.1:8765/mcp",
        worker=True,
        tunnel=True,
        domain="x.ngrok-free.app",
        api_port=9000,
    )
    assert [s.name for s in services] == ["tools", "api", "worker", "tunnel"]
    assert services[2].args == ("reviews", "run-queue", "--watch", "10", "--max-priority", "0")
    assert services[3].args == ("ops", "tunnel", "--port", "9000", "--domain", "x.ngrok-free.app")
    every = plan(tools_url="http://127.0.0.1:8765/mcp", worker=True, max_priority=None, watch_seconds=2.5)
    assert every[2].args == ("reviews", "run-queue", "--watch", "2.5")


def test_plan_on_all_interfaces_still_checks_localhost():
    api = plan(tools_url="http://127.0.0.1:8765/mcp", api_host="0.0.0.0")[1]
    assert api.port == ("127.0.0.1", 8000) and api.args[3] == "0.0.0.0"


def test_prefixed_lines_line_up():
    services = plan(tools_url="http://127.0.0.1:8765/mcp", worker=True)
    width = names_width(services)
    assert prefixed("api", width, "hello\n") == "   api | hello"
    assert prefixed("worker", width, "x") == "worker | x"


def _python(code: str):
    return lambda service: [sys.executable, "-c", code]


def test_the_stack_streams_output_and_stops_what_it_started():
    lines: list[str] = []
    code = (
        "import time; print('ready', flush=True);"
        " print('public URL: https://a.ngrok.app', flush=True); time.sleep(120)"
    )
    stack = Stack(echo=lines.append, launcher=_python(code))
    first = stack.start(Service("one", ()))
    second = stack.start(Service("two", ()))
    assert stack.wait_ready(first, lambda: any("ready" in line for line in first.lines))
    assert stack.wait_ready(second, lambda: any("ready" in line for line in second.lines))
    assert stack.tunnel_url == "https://a.ngrok.app"
    assert stack.exited() is None
    started = time.monotonic()
    stopped = stack.stop(grace=5)
    assert [name for name, _, _ in stopped] == ["two", "one"]  # newest first
    assert all(code is not None for _, _, code in stopped)
    assert first.process.poll() is not None and second.process.poll() is not None
    assert time.monotonic() - started < 15
    assert "   one | ready" in lines and "   two | ready" in lines


def test_the_stack_notices_a_service_that_exits():
    stack = Stack(echo=lambda line: None, launcher=_python("import sys; sys.exit(3)"))
    running = stack.start(Service("quits", ()))
    assert not stack.wait_ready(running, lambda: False)
    assert stack.wait().service.name == "quits"
    assert stack.stop() == [("quits", running.process.pid, 3)]


def test_a_busy_port_is_refused(tmp_path):
    import socket

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert not port_free("127.0.0.1", port)
        stack = Stack(echo=lambda line: None, launcher=_python("pass"))
        with pytest.raises(StackError, match="already in use"):
            stack.start(Service("api", (), port=("127.0.0.1", port)))
        assert stack.running == []
