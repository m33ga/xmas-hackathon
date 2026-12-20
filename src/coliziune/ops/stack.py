"""`coliziune ops up`: the tool server, the API, the review worker and the tunnel, as one supervised stack.

Each service is a `coliziune` command in its own process, started in order; the next one starts only when
the one before answers its health check. Their output is streamed with a name prefix. Ctrl+C, or any
service exiting, stops them all, newest first: an interrupt first (so the tunnel stops ngrok and the worker
puts its review back in the queue), then the whole process tree after a grace period. Only processes this
command started are ever stopped.

Windows and macOS/Linux differ only in how a child is interrupted: on Windows each child gets its own
process group and a CTRL_BREAK_EVENT (the CLI turns it into Ctrl+C), elsewhere its own session and SIGINT.
"""

import contextlib
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit

IS_WINDOWS = sys.platform == "win32"
GRACE_SECONDS = 10.0
TUNNEL_URL_PREFIX = "public URL: "


@dataclass(frozen=True)
class Service:
    name: str
    args: tuple[str, ...]
    """Arguments of `coliziune`, e.g. ('api', 'serve', '--port', '8000')."""
    url: str | None = None
    """Where it answers, shown once it is up."""
    port: tuple[str, int] | None = None
    """(host, port) that must be free before it starts."""
    ready_timeout: float = 60.0


def url_port(url: str) -> tuple[str, int]:
    """Host and port of an http URL, with the scheme's default port."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http URL: {url!r}")
    return parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def plan(
    *,
    tools_url: str,
    api_host: str = "127.0.0.1",
    api_port: int = 8000,
    worker: bool = False,
    watch_seconds: float = 10,
    max_priority: int | None = 0,
    tunnel: bool = False,
    domain: str | None = None,
) -> list[Service]:
    """The services to start, in order. The tool server listens where TOOLS_URL points."""
    tools_host, tools_port = url_port(tools_url)
    shown_host = "127.0.0.1" if api_host in ("0.0.0.0", "::") else api_host
    services = [
        Service("tools", ("tools", "serve", "--http", str(tools_port)), tools_url, (tools_host, tools_port)),
        Service(
            "api",
            ("api", "serve", "--host", api_host, "--port", str(api_port)),
            f"http://{shown_host}:{api_port}/api/v1/docs",
            (shown_host, api_port),
        ),
    ]
    if worker:
        args = ["reviews", "run-queue", "--watch", f"{watch_seconds:g}"]
        if max_priority is not None:
            args += ["--max-priority", str(max_priority)]
        services.append(Service("worker", tuple(args)))
    if tunnel:
        args = ["ops", "tunnel", "--port", str(api_port)]
        if domain:
            args += ["--domain", domain]
        services.append(Service("tunnel", tuple(args), ready_timeout=90.0))
    return services


def prefixed(name: str, width: int, line: str) -> str:
    return f"{name:>{width}} | {line.rstrip()}"


def port_free(host: str, port: int) -> bool:
    """Whether nothing listens on host:port yet (so a service we start is the one that answers)."""
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(1.0)
        return probe.connect_ex((host, port)) != 0


def command(service: Service) -> list[str]:
    return [sys.executable, "-m", "coliziune", *service.args]


def _popen_options() -> dict[str, object]:
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def interrupt(process: subprocess.Popen[str]) -> None:
    """Ask a child to stop as if Ctrl+C was pressed in its own console."""
    if process.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            os.killpg(process.pid, signal.SIGINT)
    except (OSError, ProcessLookupError):
        pass


def kill_tree(process: subprocess.Popen[str]) -> None:
    """Kill a child and everything it started (e.g. ngrok under the tunnel)."""
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        with contextlib.suppress(OSError, ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    if process.poll() is None:
        process.kill()


@dataclass
class Running:
    service: Service
    process: subprocess.Popen[str]
    pump: threading.Thread
    lines: list[str] = field(default_factory=list)


class Stack:
    """Starts services as child processes, streams their output, and stops exactly those processes."""

    def __init__(
        self,
        echo: Callable[[str], None] = print,
        env: dict[str, str] | None = None,
        launcher: Callable[[Service], list[str]] | None = None,
    ) -> None:
        self.echo = echo
        self.launcher = launcher or command
        self.env = {**(env if env is not None else os.environ), "PYTHONIOENCODING": "utf-8"}
        self.env["PYTHONUNBUFFERED"] = "1"
        self.running: list[Running] = []
        self.width = 6
        self.tunnel_url: str | None = None
        self._lock = threading.Lock()

    def start(self, service: Service) -> Running:
        if service.port and not port_free(*service.port):
            host, port = service.port
            raise StackError(f"{host}:{port} is already in use; stop what listens there or pick another port")
        process = subprocess.Popen(
            self.launcher(service),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=self.env,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_popen_options(),  # type: ignore[arg-type]
        )
        running = Running(service, process, threading.Thread(target=lambda: None))
        running.pump = threading.Thread(target=self._pump, args=(running,), daemon=True)
        running.pump.start()
        self.running.append(running)
        return running

    def _pump(self, running: Running) -> None:
        assert running.process.stdout is not None
        for line in running.process.stdout:
            running.lines.append(line)
            if line.startswith(TUNNEL_URL_PREFIX):
                self.tunnel_url = line[len(TUNNEL_URL_PREFIX) :].strip()
            with self._lock:
                self.echo(prefixed(running.service.name, self.width, line))

    def wait_ready(self, running: Running, probe: Callable[[], bool], poll: float = 0.5) -> bool:
        """Poll `probe` until it passes; False if the process exits or the service's timeout passes."""
        deadline = time.monotonic() + running.service.ready_timeout
        while time.monotonic() < deadline:
            if running.process.poll() is not None:
                return False
            if probe():
                return True
            time.sleep(poll)
        return False

    def exited(self) -> Running | None:
        """The first service whose process has exited, if any."""
        return next((r for r in self.running if r.process.poll() is not None), None)

    def wait(self, poll: float = 0.5) -> Running:
        """Block until a service exits (Ctrl+C raises KeyboardInterrupt here)."""
        while (done := self.exited()) is None:
            time.sleep(poll)
        return done

    def stop(self, grace: float = GRACE_SECONDS) -> list[tuple[str, int, int | None]]:
        """Stop every started process, newest first. Returns (name, pid, exit code) for each."""
        stopped: list[tuple[str, int, int | None]] = []
        for running in reversed(self.running):
            process = running.process
            interrupt(process)
            try:
                process.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                kill_tree(process)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=grace)
            running.pump.join(timeout=2)
            stopped.append((running.service.name, process.pid, process.poll()))
        self.running.clear()
        return stopped


class StackError(RuntimeError):
    """A service could not start."""


def names_width(services: Sequence[Service]) -> int:
    return max((len(s.name) for s in services), default=6)
