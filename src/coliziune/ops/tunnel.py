"""The demo tunnel: `ngrok http <port>` in front of the HTTP API, found through ngrok's local agent API.

ngrok must be installed with its authtoken configured (`ngrok config add-authtoken`, or NGROK_AUTHTOKEN
in the environment). Free ngrok shows browsers a warning page unless a request sends the
`ngrok-skip-browser-warning` header, so every request we make through the tunnel sends it.
"""

import os
import shlex
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_WEB_ADDR = "127.0.0.1:4040"
SKIP_WARNING = {"ngrok-skip-browser-warning": "1"}
HEALTH_PATH = "/api/v1/health"


class TunnelError(RuntimeError):
    """ngrok is missing, exited, or never reported a tunnel."""


def ngrok_command(executable: str, port: int, domain: str | None = None) -> list[str]:
    """The ngrok command line: logs as logfmt on stdout (no console UI), `--url` for a static domain.

    The upstream is 127.0.0.1, where `coliziune api serve` listens; `localhost` may resolve to ::1 first.
    """
    upstream = f"127.0.0.1:{port}"
    command = [executable, "http", upstream, "--log", "stdout", "--log-format", "logfmt"]
    if domain:
        command += ["--url", domain if "://" in domain else f"https://{domain}"]
    return command


def parse_logfmt(line: str) -> dict[str, str]:
    """One ngrok log line (`key=value key="quoted value"`) as a dict; malformed lines give what parses."""
    lexer = shlex.shlex(line.strip(), posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.escape = ""
    try:
        tokens = list(lexer)
    except ValueError:
        tokens = line.split()
    return dict(token.split("=", 1) for token in tokens if "=" in token)


def public_url(tunnels: dict[str, Any], port: int) -> str | None:
    """The https URL of the tunnel that forwards to `port`, from the agent API's /api/tunnels JSON."""
    for tunnel in tunnels.get("tunnels", []):
        url = tunnel.get("public_url", "")
        addr = str(tunnel.get("config", {}).get("addr", ""))
        if url.startswith("https://") and addr.rstrip("/").endswith(f":{port}"):
            return url
    return None


@dataclass
class Tunnel:
    process: subprocess.Popen[str]
    output: deque[str] = field(default_factory=lambda: deque(maxlen=50))
    web_addr: str | None = None
    url: str | None = None

    def last_lines(self, count: int = 15) -> str:
        return "\n".join(list(self.output)[-count:])

    def wait(self) -> int:
        """Block until ngrok exits; polls so Ctrl+C reaches us on Windows too."""
        while self.process.poll() is None:
            time.sleep(0.5)
        return self.process.returncode

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def start(port: int, domain: str | None = None, timeout: float = 30.0) -> Tunnel:
    """Start ngrok and wait until its agent API lists our tunnel; raises TunnelError otherwise."""
    executable = shutil.which("ngrok")
    if executable is None:
        raise TunnelError("ngrok is not installed or not on PATH; get it from https://ngrok.com/download")
    env = dict(os.environ)
    if not env.get("NGROK_AUTHTOKEN"):
        env.pop("NGROK_AUTHTOKEN", None)  # an empty value from .env must not hide the configured token
    process = subprocess.Popen(
        ngrok_command(executable, port, domain),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        # Its own process group: Ctrl+C reaches only us, and we stop ngrok in order.
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        start_new_session=os.name != "nt",
    )
    tunnel = Tunnel(process)
    threading.Thread(target=_read_output, args=(tunnel,), daemon=True).start()
    try:
        tunnel.url = _wait_for_url(tunnel, port, timeout)
    except BaseException:
        tunnel.stop()
        raise
    return tunnel


def check_health(
    url: str, client: httpx.Client | None = None, attempts: int = 1, delay: float = 2.0
) -> tuple[int | None, str]:
    """GET /api/v1/health through the tunnel: (status code, body), or (None, the error).

    Tries up to `attempts` times until it gets a 200, since the tunnel may come up before the API.
    """
    if client is None:
        with httpx.Client(timeout=15) as own:
            return check_health(url, own, attempts, delay)
    result = _health_once(url, client)
    for _ in range(attempts - 1):
        if result[0] == 200:
            break
        time.sleep(delay)
        result = _health_once(url, client)
    return result


def _health_once(url: str, client: httpx.Client) -> tuple[int | None, str]:
    try:
        response = client.get(url.rstrip("/") + HEALTH_PATH, headers=SKIP_WARNING)
    except httpx.HTTPError as error:
        return None, str(error)
    if "json" not in response.headers.get("content-type", ""):
        code = response.headers.get("ngrok-error-code", "")
        return (
            response.status_code,
            f"not the API ({code or 'non-JSON answer'}); is `coliziune api serve` running?",
        )
    return response.status_code, response.text


def _read_output(tunnel: Tunnel) -> None:
    assert tunnel.process.stdout is not None
    for line in tunnel.process.stdout:
        tunnel.output.append(line.rstrip())
        fields = parse_logfmt(line)
        if fields.get("msg") == "starting web service" and fields.get("addr"):
            tunnel.web_addr = fields["addr"]


def _wait_for_url(tunnel: Tunnel, port: int, timeout: float) -> str:
    deadline = time.monotonic() + timeout
    with httpx.Client(timeout=2) as client:
        while time.monotonic() < deadline:
            if tunnel.process.poll() is not None:
                time.sleep(0.2)  # let the reader thread take the last lines
                raise TunnelError(
                    f"ngrok exited with code {tunnel.process.returncode}:\n{tunnel.last_lines()}"
                )
            try:
                api = f"http://{tunnel.web_addr or DEFAULT_WEB_ADDR}/api/tunnels"
                if url := public_url(client.get(api).json(), port):
                    return url
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.5)
    raise TunnelError(f"ngrok reported no tunnel within {timeout:.0f}s:\n{tunnel.last_lines()}")
