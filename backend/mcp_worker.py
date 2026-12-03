"""Isolated per-run SDMX MCP worker subprocess.

Runs one pinned, unmodified `sdmx-mcp` server in its own OS process, so concurrent
users on different registries or modes never share state. The mode
(`WORKBENCH_PROTOCOL_MODE`) only chooses which folder `server.py` is imported from:
`vendor/legacy/` (upstream unicef-drp/sdmx-mcp main) or `vendor/pr151/` (pull request
#151). Before importing, the folder must hold exactly the pinned files, byte for byte
(`vendor/pins.json`); otherwise the worker exits without serving anything. It is started
isolated (`python -I -B`) with a minimal environment (`backend.pins.worker_env`): the
only SDMX_* settings are the registry URL and, if the user turns unit probes off,
`SDMX_DISCOVERY_UNITS=false`. No server function is replaced. The Workbench adds wire
tracing (event hooks on the server's own HTTP client, settings unchanged; the response
hook reads the body for the X-Ray preview, which the pinned servers' non-streaming
requests read anyway) and its own argument check before a tool call reaches the server.
Third-party libraries are the Workbench's installed versions, not pinned per mode.

Protocol over stdin/stdout (newline-delimited JSON):
  -> {"id": "1", "op": "list_tools"}
  -> {"id": "2", "op": "call_tool", "name": "search_dataflows", "arguments": {...}}
  -> {"id": "3", "op": "shutdown"}

Wire trace events are emitted immediately as:
  <- {"type": "http_wire", "callId": "...", ...}
Responses to operations are emitted as:
  <- {"type": "rpc_result", "id": "...", "ok": true, "result": ...}
"""

from __future__ import annotations

import sys

# Never write compiled caches beside the pinned files (verify_server_dir refuses a __pycache__).
sys.dont_write_bytecode = True

import asyncio  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import httpx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.modes import resolve_protocol_mode  # noqa: E402
from backend.pins import load_pins, verify_server_dir  # noqa: E402
from backend.security import SecurityError, validate_tool_arguments  # noqa: E402

PROTOCOL_MODE = resolve_protocol_mode(os.getenv("WORKBENCH_PROTOCOL_MODE"))
PIN = load_pins()[PROTOCOL_MODE]
# Raises PinMismatchError (and the worker exits) if any byte differs from the pin.
SERVER_DIR = verify_server_dir(PROTOCOL_MODE)
sys.path.insert(0, str(SERVER_DIR))

import server  # noqa: E402
from fastmcp import Client  # noqa: E402

if Path(server.__file__).resolve().parent != SERVER_DIR.resolve():
    raise RuntimeError(f"Imported {server.__file__}, expected a server from {SERVER_DIR}.")

_active_call_id: str | None = None
_request_starts: dict[int, float] = {}


def _emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


async def _on_request(request: httpx.Request) -> None:
    _request_starts[id(request)] = time.perf_counter()


async def _on_response(response: httpx.Response) -> None:
    req = response.request
    started = _request_starts.pop(id(req), None)
    duration_ms = round((time.perf_counter() - started) * 1000, 1) if started is not None else None
    try:
        raw_bytes = await response.aread()
        size_bytes = len(raw_bytes)
        preview = raw_bytes[:360].decode("utf-8", errors="replace").strip()
    except Exception:
        size_bytes = 0
        preview = ""

    _emit(
        {
            "type": "http_wire",
            "callId": _active_call_id,
            "method": req.method,
            "url": str(req.url),
            "accept": req.headers.get("accept") or "(none)",
            "acceptLanguage": req.headers.get("accept-language") or "",
            "userAgent": req.headers.get("user-agent") or "",
            "statusCode": response.status_code,
            "reason": response.reason_phrase or "",
            "contentType": response.headers.get("content-type") or "",
            "durationMs": duration_ms,
            "bytes": size_bytes,
            "bodyPreview": preview,
        }
    )


def _attach_wire_tracing() -> None:
    """Add trace hooks to the client the server's own lifespan created.

    The client keeps every setting the pinned server gave it (timeout, redirects,
    headers); only observers are added.
    """
    client = server._http_client
    if client is None:
        raise RuntimeError("The pinned server did not create its HTTP client; cannot trace the wire.")
    hooks = client.event_hooks
    client.event_hooks = {
        "request": [*hooks.get("request", []), _on_request],
        "response": [*hooks.get("response", []), _on_response],
    }


def _format_tool_schema(tool: Any) -> dict[str, Any]:
    input_schema = getattr(tool, "inputSchema", None) or {"type": "object", "properties": {}}
    return {
        "name": tool.name,
        "description": (tool.description or "").strip()[:1024],
        "input_schema": input_schema,
    }


async def _worker_loop() -> None:
    global _active_call_id

    async with Client(server.mcp) as mcp_client:
        _attach_wire_tracing()
        _emit(
            {
                "type": "worker_ready",
                "protocolMode": PROTOCOL_MODE,
                "baseUrl": server.BASE,
                "serverRepo": PIN["repo"],
                "serverCommit": PIN["commit"],
                # Every SDMX_* setting this server sees, so a changed default is visible in the trace.
                "serverSettings": {k: v for k, v in sorted(os.environ.items()) if k.startswith("SDMX_")},
            }
        )

        loop = asyncio.get_running_loop()
        while True:
            line = await loop.run_in_executor(None, sys.stdin.readline)
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                _emit({"type": "rpc_result", "id": None, "ok": False, "error": f"Bad JSON: {exc}"})
                continue

            req_id = msg.get("id")
            op = msg.get("op")

            if op == "shutdown":
                _emit({"type": "rpc_result", "id": req_id, "ok": True, "result": {"stopped": True}})
                break

            if op == "list_tools":
                try:
                    tools = await mcp_client.list_tools()
                    _emit(
                        {
                            "type": "rpc_result",
                            "id": req_id,
                            "ok": True,
                            "result": [_format_tool_schema(t) for t in tools],
                        }
                    )
                except Exception as exc:
                    _emit({"type": "rpc_result", "id": req_id, "ok": False, "error": str(exc)})
                continue

            if op == "call_tool":
                tool_name = str(msg.get("name") or "")
                arguments = msg.get("arguments") or {}
                _active_call_id = str(req_id or "")
                started = time.perf_counter()
                try:
                    validate_tool_arguments(tool_name, arguments)
                    call_res = await mcp_client.call_tool(tool_name, arguments)
                    text_parts = [
                        getattr(block, "text", "")
                        for block in (call_res.content or [])
                        if getattr(block, "text", None) is not None
                    ]
                    raw_text = "\n".join(text_parts)
                    duration_ms = round((time.perf_counter() - started) * 1000, 1)
                    _emit(
                        {
                            "type": "rpc_result",
                            "id": req_id,
                            "ok": True,
                            "durationMs": duration_ms,
                            "result": raw_text,
                        }
                    )
                except SecurityError as exc:
                    duration_ms = round((time.perf_counter() - started) * 1000, 1)
                    _emit(
                        {
                            "type": "rpc_result",
                            "id": req_id,
                            "ok": False,
                            "durationMs": duration_ms,
                            "error": f"Security validation blocked tool call: {exc}",
                        }
                    )
                except Exception as exc:
                    duration_ms = round((time.perf_counter() - started) * 1000, 1)
                    _emit(
                        {
                            "type": "rpc_result",
                            "id": req_id,
                            "ok": False,
                            "durationMs": duration_ms,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
                finally:
                    _active_call_id = None
                continue

            _emit({"type": "rpc_result", "id": req_id, "ok": False, "error": f"Unknown op: {op}"})


if __name__ == "__main__":
    asyncio.run(_worker_loop())
