"""A scripted OpenAI-compatible chat server, so reviews can run end to end without a GPU.

The server is stateless: it picks its answer from the conversation in each request.

- A script is either one review (the answer to every request) or a list of turns. Turn n answers the
  request that already holds n assistant messages; a turn is a review, or {"call": tool, "args": {...}}.
  A tool turn the request cannot take (no tools on offer) is skipped for the next review.
- Native tool calling: a tool turn becomes an OpenAI tool call; a review becomes a call to `final_result`
  when the request offers it.
- Like LM Studio, a request for `response_format` `json_object` gets HTTP 400.
- Structured mode: answers are JSON text. When the system prompt asks for an `Action` (harness mode),
  turns are wrapped as {"action": "call", ...} or {"action": "finish", "review": ...}.
- Without a script it reports one low finding on the first changed provision. When tools are on offer, it
  first looks that provision up, and it cites the first version id it has seen outside the instructions.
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
_VERSION_RE = re.compile(_PROVISION_RE.pattern + r"@\d{4}-\d{2}-\d{2}")
_ACTION_SCHEMA = '"title": "Action"'
RESPONSE_FORMATS = {"text", "json_schema"}
"""Like LM Studio, which refuses the OpenAI `json_object` format with HTTP 400."""

Script = dict[str, Any] | list[dict[str, Any]]


def default_answer(prompt: str, seen: str = "") -> dict[str, Any]:
    match = _PROVISION_RE.search(prompt)
    if match is None:
        return {"findings": [], "affected": []}
    target = match.group(0)
    version = _VERSION_RE.search(seen)
    return {
        "findings": [
            {
                "kind": "affected_provision",
                "severity": "low",
                "title": "Prevedere modificată",
                "explanation": f"Modificarea afectează {target}. Răspuns generat de modelul de test.",
                "target": target,
                "citations": [version.group(0)] if version else [],
            }
        ],
        "affected": [],
    }


def _text(messages: list[dict[str, Any]], roles: set[str]) -> str:
    return "\n".join(str(m.get("content") or "") for m in messages if m.get("role") in roles)


def choose_turn(request: dict[str, Any], script: Script | None) -> dict[str, Any]:
    """The review or tool call to answer this request with."""
    messages = request.get("messages", [])
    turn = sum(1 for m in messages if m.get("role") == "assistant")
    if isinstance(script, list):
        remaining = script[min(turn, len(script) - 1) :]
        if not _can_call(request):  # e.g. the last structured step, which only takes a review
            remaining = [t for t in remaining if "call" not in t] or remaining
        return remaining[0]
    if script is not None:
        return script
    prompt = _text(messages, {"user"})
    target = _PROVISION_RE.search(prompt)
    if turn == 0 and target and _can_call(request):
        return {"call": "get_provision", "args": {"id": target.group(0)}}
    return default_answer(prompt, _text(messages, {"user", "tool"}))


def _offered(request: dict[str, Any]) -> set[str]:
    return {tool["function"]["name"] for tool in request.get("tools", []) if tool.get("type") == "function"}


def _can_call(request: dict[str, Any]) -> bool:
    return _offers_tools(request) or _wants_action(request)


def _offers_tools(request: dict[str, Any]) -> bool:
    return bool(_offered(request) - {"final_result"})


def _wants_action(request: dict[str, Any]) -> bool:
    return _ACTION_SCHEMA in _text(request.get("messages", []), {"system", "developer"})


def _completion(request: dict[str, Any], turn: dict[str, Any]) -> dict[str, Any]:
    messages = request.get("messages", [])
    index = sum(1 for m in messages if m.get("role") == "assistant")
    is_call = "call" in turn
    if _wants_action(request):
        if is_call:
            turn = {"action": "call", "tool": turn["call"], "args": turn.get("args", {})}
        else:
            turn = {"action": "finish", "review": turn}
        is_call = False
    if is_call or "final_result" in _offered(request):
        name, args = (turn["call"], turn.get("args", {})) if is_call else ("final_result", turn)
        arguments = json.dumps(args, ensure_ascii=False)
        message: dict[str, Any] = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{index}",
                    "type": "function",
                    "function": {"name": name, "arguments": arguments},
                }
            ],
        }
        finish = "tool_calls"
    else:
        arguments = json.dumps(turn, ensure_ascii=False)
        message = {"role": "assistant", "content": arguments}
        finish = "stop"
    prompt_tokens = sum(len(str(m.get("content") or "").split()) for m in messages)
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


def _handler(script: Script | None) -> type[BaseHTTPRequestHandler]:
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
            response_format = (request.get("response_format") or {}).get("type", "text")
            if response_format not in RESPONSE_FORMATS:
                self._send(400, {"error": "'response_format.type' must be 'json_schema' or 'text'"})
                return
            self._send(200, _completion(request, choose_turn(request, script)))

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
