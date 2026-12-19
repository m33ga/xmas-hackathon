"""A scripted OpenAI-compatible chat server, so reviews can run end to end without a GPU.

It answers every chat completion with the same review. When the request offers a `final_result` tool
(native tool calling) the answer is a call to that tool; otherwise it is the JSON as message text
(structured mode). Without a script, it reports one finding on the first provision id in the user prompt.
"""

import json
import logging
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MODEL_NAME = "coliziune-fake"
_PROVISION_RE = re.compile(r"md/[a-z0-9-]+(?:/(?:art|alin|lit|pct)-[a-z0-9-]+)+")


def default_answer(prompt: str) -> dict[str, Any]:
    match = _PROVISION_RE.search(prompt)
    if match is None:
        return {"findings": [], "affected": []}
    target = match.group(0)
    return {
        "findings": [
            {
                "kind": "affected_provision",
                "severity": "low",
                "title": "Prevedere modificată",
                "explanation": f"Modificarea afectează {target}. Răspuns generat de modelul de test.",
                "target": target,
                "citations": [],
            }
        ],
        "affected": [],
    }


def _completion(request: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    tools = {tool["function"]["name"] for tool in request.get("tools", []) if tool.get("type") == "function"}
    arguments = json.dumps(answer, ensure_ascii=False)
    if "final_result" in tools:
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "final_result", "arguments": arguments},
                }
            ],
        }
        finish = "tool_calls"
    else:
        message = {"role": "assistant", "content": arguments}
        finish = "stop"
    prompt_tokens = sum(len(str(m.get("content", "")).split()) for m in request.get("messages", []))
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion",
        "created": 0,
        "model": request.get("model", MODEL_NAME),
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": len(arguments.split()),
            "total_tokens": prompt_tokens + len(arguments.split()),
        },
    }


def _handler(script: dict[str, Any] | None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.rstrip("/").endswith("/models"):
                self._send(200, {"object": "list", "data": [{"id": MODEL_NAME, "object": "model"}]})
                return
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._send(404, {"error": "not found"})
                return
            request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            user = [m for m in request.get("messages", []) if m.get("role") == "user"]
            prompt = "\n".join(str(m.get("content", "")) for m in user)
            self._send(200, _completion(request, script or default_answer(prompt)))

        def _send(self, status: int, body: dict[str, Any]) -> None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:
            log.debug(format, *args)

    return Handler


def serve(host: str = "127.0.0.1", port: int = 1235, script: Path | None = None) -> ThreadingHTTPServer:
    """Creates the server; call `serve_forever()` on it, or use `start_in_thread`."""
    answer = json.loads(script.read_text(encoding="utf-8")) if script else None
    return ThreadingHTTPServer((host, port), _handler(answer))


def start_in_thread(script: Path | None = None) -> tuple[ThreadingHTTPServer, str]:
    """Starts the server on a free port in a daemon thread. Returns it and its OpenAI base URL."""
    server = serve(port=0, script=script)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host, port = server.server_address[:2]
    return server, f"http://{host}:{port}/v1"
