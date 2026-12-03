"""Orchestrates isolated SDMX MCP workers and multi-provider tool-use loops with live SSE tracing."""

from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anthropic
import httpx

from backend.pins import worker_env
from backend.presets import PROVIDERS_BY_ID, estimate_cost_usd

ROOT = Path(__file__).resolve().parent.parent
WORKER_SCRIPT = ROOT / "backend" / "mcp_worker.py"

SYSTEM_PROMPT = """You are an official-statistics analyst connected to an SDMX 2.1 registry via MCP tools.

Rules you must follow:
1. NEVER invent, estimate, or recall statistical figures from training data. Every numeric figure MUST come from an MCP tool result in this conversation.
2. Start by discovering the right dataflow (`search_dataflows`, `list_agencies`, or `describe_flow`), inspect dimensions and codes (`describe_flow`, `list_codes`) when needed, and fetch exact observations using `get_single_observation`, `get_time_series`, `get_indicator_table`, or `query_data`.
3. If an MCP tool returns an HTTP error (e.g., 406, 422, 403, JSONDecodeError) or 0 matching results (e.g., Arabic query stripped by tokenizer), explain honestly and clearly what the registry/MCP returned — do NOT fabricate an answer.
4. In your final answer, always state:
   - The exact value(s), unit of measure (if present), and time period
   - The official dataflow reference (`flowRef`)
   - The exact official SDMX query URL returned by the MCP tool (when available)
5. Keep your final response concise, clear, and suitable for a statistical office executive."""

_RETRYABLE_LLM_STATUS = frozenset({408, 429, 500, 502, 503, 504, 529})


class LLMProviderError(RuntimeError):
    """Raised on provider authentication, rate-limit, or API errors."""


def _server_identity(ready: dict[str, Any]) -> dict[str, Any]:
    """Which pinned server a run used and every SDMX_* setting it saw, for the run trace."""
    return {
        "repo": ready.get("serverRepo"),
        "commit": ready.get("serverCommit"),
        "settings": ready.get("serverSettings", {}),
    }


class IsolatedMCPWorker:
    """Manages one short-lived `mcp_worker.py` subprocess for a single request."""

    def __init__(self, *, base_url: str, protocol_mode: str, discovery_units: bool = True) -> None:
        self.base_url = base_url
        self.protocol_mode = protocol_mode
        self.discovery_units = discovery_units
        self._proc: asyncio.subprocess.Process | None = None

    def build_env(self) -> dict[str, str]:
        """Minimal environment (see `worker_env`): no keys, no inherited SDMX_* settings.

        Unit probes are the server's default; only a user who turns them off changes a setting.
        """
        env = worker_env(base_url=self.base_url, mode=self.protocol_mode)
        if not self.discovery_units:
            env["SDMX_DISCOVERY_UNITS"] = "false"
        return env

    async def start(self) -> dict[str, Any]:
        self._proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",  # isolated: ignore PYTHON* variables, user site-packages and the current directory
            "-B",  # never write compiled caches next to the pinned files
            str(WORKER_SCRIPT),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self.build_env(),
        )
        # Wait for worker_ready line
        while True:
            raw = await asyncio.wait_for(self._read_line(), timeout=20.0)
            if raw is None:
                stderr_text = await self._read_stderr()
                raise RuntimeError(f"SDMX MCP worker exited early: {stderr_text[:400]}")
            if raw.get("type") == "worker_ready":
                return raw

    async def _read_line(self) -> dict[str, Any] | None:
        assert self._proc and self._proc.stdout
        while True:
            line = await self._proc.stdout.readline()
            if not line:
                return None
            decoded = line.decode("utf-8", errors="replace").strip()
            if not decoded:
                continue
            try:
                return json.loads(decoded)
            except json.JSONDecodeError:
                continue

    async def _read_stderr(self) -> str:
        if not self._proc or not self._proc.stderr:
            return ""
        try:
            data = await asyncio.wait_for(self._proc.stderr.read(), timeout=1.0)
            return data.decode("utf-8", errors="replace")
        except Exception:
            return ""

    async def _send(self, payload: dict[str, Any]) -> None:
        assert self._proc and self._proc.stdin
        self._proc.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        await self._proc.stdin.drain()

    async def list_tools(self) -> list[dict[str, Any]]:
        req_id = f"list-{uuid.uuid4().hex[:8]}"
        await self._send({"id": req_id, "op": "list_tools"})
        while True:
            msg = await asyncio.wait_for(self._read_line(), timeout=15.0)
            if msg is None:
                raise RuntimeError("SDMX MCP worker closed while listing tools.")
            if msg.get("type") == "rpc_result" and msg.get("id") == req_id:
                if not msg.get("ok"):
                    raise RuntimeError(msg.get("error") or "Failed to list MCP tools.")
                return list(msg.get("result") or [])

    async def call_tool_stream(
        self,
        *,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
        timeout_seconds: float = 45.0,
    ) -> AsyncIterator[dict[str, Any]]:
        await self._send({"id": call_id, "op": "call_tool", "name": name, "arguments": arguments})
        deadline = time.monotonic() + timeout_seconds
        while True:
            remaining = max(0.5, deadline - time.monotonic())
            msg = await asyncio.wait_for(self._read_line(), timeout=remaining)
            if msg is None:
                raise RuntimeError("SDMX MCP worker terminated unexpectedly during tool call.")
            if msg.get("type") == "http_wire":
                yield msg
                continue
            if msg.get("type") == "rpc_result" and msg.get("id") == call_id:
                yield msg
                return

    async def close(self) -> None:
        if not self._proc:
            return
        try:
            if self._proc.returncode is None and self._proc.stdin:
                try:
                    await self._send({"id": "bye", "op": "shutdown"})
                    await asyncio.wait_for(self._proc.wait(), timeout=2.0)
                except Exception:
                    self._proc.kill()
                    await self._proc.wait()
        finally:
            self._proc = None


def _extract_provenance(tool_name: str, raw_result: str) -> dict[str, Any] | None:
    """Pull structured provenance fields from SDMX MCP JSON responses when present."""
    try:
        parsed = json.loads(raw_result)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None

    source = parsed.get("source") if isinstance(parsed.get("source"), dict) else {}
    prov = parsed.get("provenance") if isinstance(parsed.get("provenance"), dict) else {}
    query_url = source.get("queryURL") or prov.get("queryURL") or parsed.get("queryURL")
    flow_ref = source.get("flowRef") or prov.get("resolvedFlowRef") or parsed.get("flowRef")
    status = parsed.get("status")
    value = parsed.get("value")
    period = parsed.get("period")
    unit = parsed.get("unit")

    if any(v is not None for v in (query_url, value, period, unit)):
        return {
            "tool": tool_name,
            "status": status,
            "value": value,
            "period": period,
            "unit": unit,
            "flowRef": flow_ref,
            "queryURL": query_url,
        }
    return None


async def run_registry_probe(
    *,
    base_url: str,
    protocol_mode: str,
    sample_query: str = "GDP",
) -> dict[str, Any]:
    """Deterministic, zero-API-key live wire test against a target SDMX registry."""
    started = time.perf_counter()
    worker = IsolatedMCPWorker(base_url=base_url, protocol_mode=protocol_mode)
    steps: list[dict[str, Any]] = []
    wire_packets: list[dict[str, Any]] = []

    server_identity: dict[str, Any] = {}
    try:
        server_identity = _server_identity(await worker.start())
        tools = await worker.list_tools()

        for tool_name, args in (
            ("list_agencies", {}),
            ("search_dataflows", {"query": sample_query, "limit": 5}),
        ):
            call_id = f"probe-{uuid.uuid4().hex[:8]}"
            step_wire: list[dict[str, Any]] = []
            rpc_result: dict[str, Any] | None = None
            async for ev in worker.call_tool_stream(call_id=call_id, name=tool_name, arguments=args):
                if ev.get("type") == "http_wire":
                    step_wire.append(ev)
                    wire_packets.append(ev)
                elif ev.get("type") == "rpc_result":
                    rpc_result = ev
            ok = bool(rpc_result and rpc_result.get("ok"))
            raw_text = str((rpc_result or {}).get("result") or "")
            summary = ""
            if ok:
                try:
                    parsed = json.loads(raw_text)
                    if isinstance(parsed, list):
                        summary = f"Returned {len(parsed)} item(s)"
                    elif isinstance(parsed, dict):
                        summary = f"status={parsed.get('status', 'ok')}"
                except Exception:
                    summary = f"{len(raw_text)} chars"
            else:
                summary = str((rpc_result or {}).get("error") or "Tool call failed")

            steps.append(
                {
                    "callId": call_id,
                    "tool": tool_name,
                    "arguments": args,
                    "ok": ok,
                    "durationMs": (rpc_result or {}).get("durationMs"),
                    "summary": summary,
                    "resultPreview": raw_text[:1500] if ok else str((rpc_result or {}).get("error") or ""),
                    "wire": step_wire,
                }
            )
            # If the first call failed (e.g., Legacy 406 or XML parse failure), still report cleanly
            if not ok:
                break

        return {
            "ok": all(s["ok"] for s in steps) and len(steps) > 0,
            "baseUrl": base_url,
            "protocolMode": protocol_mode,
            "server": server_identity,
            "toolCount": len(tools),
            "durationMs": round((time.perf_counter() - started) * 1000, 1),
            "httpRequests": len(wire_packets),
            "steps": steps,
        }
    finally:
        await worker.close()


MAX_STEPS_HARD_CAP = 25

# Curated 10-tool core surface: cuts per-turn tool schema tokens by ~70% vs all 31 tools
# while covering discovery, structure inspection, code lookup, and all data shapes.
LEAN_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "list_agencies",
        "search_dataflows",
        "describe_flow",
        "list_dimensions",
        "list_codes",
        "find_indicator_candidates",
        "get_single_observation",
        "get_time_series",
        "get_indicator_table",
        "query_data",
    }
)


def _select_and_trim_tools(
    all_tools: list[dict[str, Any]],
    *,
    tool_profile: str,
) -> list[dict[str, Any]]:
    selected = (
        [t for t in all_tools if t.get("name") in LEAN_TOOL_NAMES]
        if tool_profile == "lean"
        else list(all_tools)
    )
    if not selected:
        selected = list(all_tools)

    prepared: list[dict[str, Any]] = []
    max_desc = 280 if tool_profile == "lean" else 1024
    for tool in selected:
        desc = " ".join(str(tool.get("description") or "").split())
        if len(desc) > max_desc:
            desc = desc[: max_desc - 1].rstrip() + "…"
        prepared.append(
            {
                "name": tool["name"],
                "description": desc,
                "input_schema": tool.get("input_schema") or {"type": "object", "properties": {}},
            }
        )
    return prepared


def _prepare_tools_for_anthropic(
    all_tools: list[dict[str, Any]],
    *,
    tool_profile: str,
) -> list[dict[str, Any]]:
    """Filter and trim tool definitions, attaching an ephemeral prompt-cache breakpoint."""
    prepared = _select_and_trim_tools(all_tools, tool_profile=tool_profile)
    if prepared:
        # Cache all tool definitions + system prompt across turns at 0.1x input cost.
        prepared[-1]["cache_control"] = {"type": "ephemeral"}
    return prepared


def _prepare_tools_for_openai(
    all_tools: list[dict[str, Any]],
    *,
    tool_profile: str,
) -> list[dict[str, Any]]:
    """Describe MCP tools in the OpenAI Chat Completions function-calling shape."""
    trimmed = _select_and_trim_tools(all_tools, tool_profile=tool_profile)
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            },
        }
        for t in trimmed
    ]


def _compact_tool_output(raw_text: str, *, max_chars: int) -> str:
    """Minify JSON tool outputs and cap length to prevent context bloat."""
    text = raw_text
    if text.lstrip().startswith(("{", "[")):
        try:
            parsed = json.loads(text)
            text = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))
        except Exception:
            pass
    if len(text) > max_chars:
        text = (
            text[:max_chars]
            + "\n...[truncated for token efficiency; narrow with limit or filters if needed]"
        )
    return text


def _messages_with_cache_breakpoint(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a shallow copy of messages with a single ephemeral cache breakpoint on the
    most recent user message so growing multi-turn prefixes read from Anthropic cache (0.1x).
    """
    if len(messages) < 2:
        return messages
    cloned: list[dict[str, Any]] = []
    last_user_idx = -1
    for idx, msg in enumerate(messages):
        if msg.get("role") == "user":
            last_user_idx = idx
        cloned.append(msg)
    if last_user_idx < 0:
        return cloned

    target = cloned[last_user_idx]
    content = target.get("content")
    if isinstance(content, list) and content:
        new_blocks = [dict(b) if isinstance(b, dict) else b for b in content]
        if isinstance(new_blocks[-1], dict):
            new_blocks[-1]["cache_control"] = {"type": "ephemeral"}
        cloned[last_user_idx] = {"role": "user", "content": new_blocks}
    elif isinstance(content, str) and content:
        cloned[last_user_idx] = {
            "role": "user",
            "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}],
        }
    return cloned


@dataclass
class TurnResult:
    assistant_message: dict[str, Any]
    tool_calls: list[dict[str, Any]]
    text_parts: list[str]
    stop_reason: str
    duration_ms: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class LLMProvider(ABC):
    """Provider-agnostic interface for running one tool-use turn against an LLM."""

    provider_id: str
    provider_label: str
    supports_prompt_cache: bool = False

    @abstractmethod
    def prepare_tools(
        self,
        all_tools: list[dict[str, Any]],
        *,
        tool_profile: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Return `(provider_tools, tool_names)`."""

    @abstractmethod
    def build_initial_messages(
        self,
        *,
        prompt: str,
        history: list[dict[str, str]],
        resume_messages: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        """Construct the provider-native message list for this run."""

    @abstractmethod
    async def complete_turn(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> TurnResult:
        """Execute one model completion turn."""

    @abstractmethod
    def append_tool_results(
        self,
        messages: list[dict[str, Any]],
        results: list[dict[str, Any]],
    ) -> None:
        """Append normalized tool results onto `messages` in the provider's format."""

    async def aclose(self) -> None:
        return None


class AnthropicProvider(LLMProvider):
    """Anthropic Messages API adapter with ephemeral prompt caching."""

    supports_prompt_cache = True

    def __init__(self, *, model_id: str, api_key: str, provider_label: str = "Claude") -> None:
        self.provider_id = "anthropic"
        self.provider_label = provider_label
        self.model_id = model_id
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=60.0)

    def prepare_tools(
        self,
        all_tools: list[dict[str, Any]],
        *,
        tool_profile: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        prepared = _prepare_tools_for_anthropic(all_tools, tool_profile=tool_profile)
        return prepared, [t["name"] for t in prepared]

    def build_initial_messages(
        self,
        *,
        prompt: str,
        history: list[dict[str, str]],
        resume_messages: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        if resume_messages:
            return list(resume_messages)
        messages: list[dict[str, Any]] = []
        for item in history[-6:]:
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": prompt})
        return messages

    async def complete_turn(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> TurnResult:
        started = time.perf_counter()
        try:
            response = await self._client.messages.create(
                model=self.model_id,
                max_tokens=2048,
                temperature=0.0,
                system=[
                    {
                        "type": "text",
                        "text": SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=tools,  # type: ignore[arg-type]
                messages=_messages_with_cache_breakpoint(messages),  # type: ignore[arg-type]
            )
        except anthropic.AuthenticationError as exc:
            raise LLMProviderError(
                "Anthropic authentication failed (401). Please check your API key."
            ) from exc
        except anthropic.RateLimitError as exc:
            raise LLMProviderError(
                "Anthropic rate limit reached (429). Please wait a moment and retry."
            ) from exc
        except anthropic.APIStatusError as exc:
            raise LLMProviderError(
                f"Anthropic API error ({exc.status_code}): {exc.message}"
            ) from exc

        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        usage = response.usage
        in_tok = int(getattr(usage, "input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        cache_read_tok = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        cache_write_tok = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)

        assistant_blocks: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []
        text_parts: list[str] = []

        for block in response.content:
            btype = getattr(block, "type", "")
            if btype == "text":
                txt = getattr(block, "text", "") or ""
                assistant_blocks.append({"type": "text", "text": txt})
                if txt.strip():
                    text_parts.append(txt)
            elif btype == "tool_use":
                tu = {
                    "type": "tool_use",
                    "id": block.id,
                    "name": block.name,
                    "input": block.input if isinstance(block.input, dict) else {},
                }
                assistant_blocks.append(tu)
                tool_calls.append({"id": block.id, "name": block.name, "input": tu["input"]})

        return TurnResult(
            assistant_message={"role": "assistant", "content": assistant_blocks},
            tool_calls=tool_calls,
            text_parts=text_parts,
            stop_reason=str(response.stop_reason or ""),
            duration_ms=duration_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cache_read_tokens=cache_read_tok,
            cache_write_tokens=cache_write_tok,
        )

    def append_tool_results(
        self,
        messages: list[dict[str, Any]],
        results: list[dict[str, Any]],
    ) -> None:
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": r["call_id"],
                        "is_error": not r["ok"],
                        "content": r["content"],
                    }
                    for r in results
                ],
            }
        )

    async def aclose(self) -> None:
        await self._client.close()


def _chat_completions_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _is_openai_reasoning_model(model_id: str) -> bool:
    name = model_id.strip().lower().split("/")[-1]
    return name.startswith(("o1", "o3", "o4"))


def _parse_openai_tool_arguments(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if not isinstance(raw_args, str) or not raw_args.strip():
        return {}
    try:
        parsed = json.loads(raw_args)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def _extract_openai_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI-compatible Chat Completions adapter (OpenAI, Gemini, Grok, OpenRouter, AI Gateway, Ollama)."""

    supports_prompt_cache = False

    def __init__(
        self,
        *,
        provider_id: str,
        provider_label: str,
        model_id: str,
        api_key: str,
        base_url: str,
        retries: int = 2,
        backoff_seconds: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.provider_id = provider_id
        self.provider_label = provider_label
        self.model_id = model_id
        self._api_key = api_key
        self._endpoint = _chat_completions_url(base_url)
        self._retries = max(0, retries)
        self._backoff = max(0.1, backoff_seconds)
        client_kwargs: dict[str, Any] = {"timeout": 90.0}
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = httpx.AsyncClient(**client_kwargs)

    def prepare_tools(
        self,
        all_tools: list[dict[str, Any]],
        *,
        tool_profile: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        prepared = _prepare_tools_for_openai(all_tools, tool_profile=tool_profile)
        return prepared, [t["function"]["name"] for t in prepared]

    def build_initial_messages(
        self,
        *,
        prompt: str,
        history: list[dict[str, str]],
        resume_messages: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        if resume_messages:
            return list(resume_messages)
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        for item in history[-6:]:
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": prompt})
        return messages

    async def _post_with_retry(self, payload: dict[str, Any]) -> httpx.Response:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        last_response: httpx.Response | None = None
        for attempt in range(self._retries + 1):
            try:
                response = await self._client.post(self._endpoint, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                if attempt == self._retries:
                    raise LLMProviderError(
                        f"{self.provider_label} network error: {type(exc).__name__}: {exc}"
                    ) from exc
                await asyncio.sleep(self._backoff * (2**attempt))
                continue
            if response.status_code not in _RETRYABLE_LLM_STATUS or attempt == self._retries:
                return response
            last_response = response
            await asyncio.sleep(self._backoff * (2**attempt))
        assert last_response is not None
        return last_response

    async def complete_turn(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> TurnResult:
        started = time.perf_counter()
        payload: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
        }
        if _is_openai_reasoning_model(self.model_id):
            payload["max_completion_tokens"] = 2048
        else:
            payload["max_tokens"] = 2048
            payload["temperature"] = 0.0

        response = await self._post_with_retry(payload)
        duration_ms = round((time.perf_counter() - started) * 1000, 1)

        if response.status_code == 401:
            raise LLMProviderError(
                f"{self.provider_label} authentication failed (401). Please check your API key."
            )
        if response.status_code == 429:
            raise LLMProviderError(
                f"{self.provider_label} rate limit reached (429). Please wait a moment and retry."
            )
        if response.status_code >= 400:
            detail = ""
            try:
                err_json = response.json()
                err_obj = err_json.get("error") if isinstance(err_json, dict) else None
                if isinstance(err_obj, dict):
                    detail = str(err_obj.get("message") or err_obj)
                elif isinstance(err_obj, str):
                    detail = err_obj
            except Exception:
                detail = response.text[:300]
            raise LLMProviderError(
                f"{self.provider_label} API error ({response.status_code}): {detail or response.reason_phrase}"
            )

        try:
            body = response.json()
        except Exception as exc:
            raise LLMProviderError(
                f"{self.provider_label} returned invalid JSON: {response.text[:240]}"
            ) from exc

        choices = body.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMProviderError(f"{self.provider_label} returned no choices.")

        choice = choices[0]
        message = choice.get("message") or {}
        finish_reason = str(choice.get("finish_reason") or "")
        text = _extract_openai_text(message.get("content"))
        text_parts = [text] if text.strip() else []

        raw_tool_calls = message.get("tool_calls") or []
        tool_calls: list[dict[str, Any]] = []
        normalized_wire_calls: list[dict[str, Any]] = []
        for idx, tc in enumerate(raw_tool_calls):
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "").strip()
            if not name:
                continue
            call_id = str(tc.get("id") or f"call_{uuid.uuid4().hex[:10]}_{idx}")
            parsed_args = _parse_openai_tool_arguments(fn.get("arguments"))
            tool_calls.append({"id": call_id, "name": name, "input": parsed_args})
            normalized_wire_calls.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(parsed_args, ensure_ascii=False),
                    },
                }
            )

        assistant_msg: dict[str, Any] = {"role": "assistant", "content": text or ""}
        if normalized_wire_calls:
            assistant_msg["tool_calls"] = normalized_wire_calls

        usage = body.get("usage") or {}
        prompt_tok = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        out_tok = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        prompt_details = usage.get("prompt_tokens_details") or {}
        cache_read_tok = int(prompt_details.get("cached_tokens") or 0)
        uncached_in_tok = max(0, prompt_tok - cache_read_tok)

        return TurnResult(
            assistant_message=assistant_msg,
            tool_calls=tool_calls,
            text_parts=text_parts,
            stop_reason=finish_reason,
            duration_ms=duration_ms,
            input_tokens=uncached_in_tok,
            output_tokens=out_tok,
            cache_read_tokens=cache_read_tok,
            cache_write_tokens=0,
        )

    def append_tool_results(
        self,
        messages: list[dict[str, Any]],
        results: list[dict[str, Any]],
    ) -> None:
        for r in results:
            content = r["content"] if r["ok"] else f"ERROR: {r['content']}"
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": r["call_id"],
                    "content": content,
                }
            )

    async def aclose(self) -> None:
        await self._client.aclose()


def build_llm_provider(
    *,
    provider_id: str,
    model_id: str,
    api_key: str,
    base_url: str | None = None,
) -> LLMProvider:
    meta = PROVIDERS_BY_ID.get(provider_id)
    if not meta:
        raise ValueError(f"Unknown LLM provider '{provider_id}'.")
    if meta.protocol == "anthropic":
        return AnthropicProvider(
            model_id=model_id,
            api_key=api_key,
            provider_label=meta.short_label,
        )
    resolved_base = (base_url or meta.default_base_url).strip()
    if not resolved_base:
        raise ValueError(f"Base URL is required for provider '{provider_id}'.")
    return OpenAICompatibleProvider(
        provider_id=meta.id,
        provider_label=meta.short_label,
        model_id=model_id,
        api_key=api_key,
        base_url=resolved_base,
    )


async def run_agent_stream(
    *,
    prompt: str,
    history: list[dict[str, str]],
    base_url: str,
    protocol_mode: str,
    model_id: str,
    api_key: str,
    auth_source: str,
    provider_id: str = "anthropic",
    provider_base_url: str | None = None,
    max_steps: int = 8,
    discovery_units: bool = True,
    tool_profile: str = "lean",
    resume_messages: list[dict[str, Any]] | None = None,
    step_offset: int = 0,
    llm_provider: LLMProvider | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run an end-to-end multi-provider LLM + SDMX MCP session, yielding live X-Ray trace events."""
    run_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    worker = IsolatedMCPWorker(
        base_url=base_url,
        protocol_mode=protocol_mode,
        discovery_units=discovery_units,
    )

    owns_provider = llm_provider is None
    llm: LLMProvider | None = llm_provider

    total_input_tokens = 0
    total_output_tokens = 0
    total_cache_read_tokens = 0
    total_cache_write_tokens = 0
    total_tool_calls = 0
    total_http_requests = 0
    provenance_items: list[dict[str, Any]] = []

    provider_meta = PROVIDERS_BY_ID.get(provider_id)
    provider_label = provider_meta.short_label if provider_meta else provider_id

    yield {
        "type": "run_started",
        "runId": run_id,
        "baseUrl": base_url,
        "protocolMode": protocol_mode,
        "toolProfile": tool_profile,
        "provider": provider_id,
        "providerLabel": provider_label,
        "model": model_id,
        "authSource": auth_source,
        "prompt": prompt,
    }

    try:
        if llm is None:
            llm = build_llm_provider(
                provider_id=provider_id,
                model_id=model_id,
                api_key=api_key,
                base_url=provider_base_url,
            )

        server_identity = _server_identity(await worker.start())
        all_tools = await worker.list_tools()
        tools, tool_names = llm.prepare_tools(all_tools, tool_profile=tool_profile)
        yield {
            "type": "mcp_ready",
            "runId": run_id,
            "server": server_identity,
            "toolCount": len(tool_names),
            "totalToolCount": len(all_tools),
            "toolProfile": tool_profile,
            "toolNames": tool_names,
            "provider": llm.provider_id,
            "supportsPromptCache": llm.supports_prompt_cache,
        }

        messages = llm.build_initial_messages(
            prompt=prompt,
            history=history,
            resume_messages=resume_messages,
        )

        final_text = ""
        reached_step_limit = False
        capped_steps = max(1, min(int(max_steps), MAX_STEPS_HARD_CAP))

        for local_step in range(1, capped_steps + 1):
            step_index = step_offset + local_step
            yield {
                "type": "llm_turn_start",
                "runId": run_id,
                "step": step_index,
                "provider": llm.provider_id,
                "providerLabel": llm.provider_label,
                "model": model_id,
            }

            turn = await llm.complete_turn(messages=messages, tools=tools)

            total_input_tokens += turn.input_tokens
            total_output_tokens += turn.output_tokens
            total_cache_read_tokens += turn.cache_read_tokens
            total_cache_write_tokens += turn.cache_write_tokens

            yield {
                "type": "llm_turn_end",
                "runId": run_id,
                "step": step_index,
                "provider": llm.provider_id,
                "providerLabel": llm.provider_label,
                "durationMs": turn.duration_ms,
                "stopReason": turn.stop_reason,
                "inputTokens": turn.input_tokens,
                "outputTokens": turn.output_tokens,
                "cacheReadTokens": turn.cache_read_tokens,
                "cacheWriteTokens": turn.cache_write_tokens,
                "thinkingNote": "\n".join(turn.text_parts) if turn.tool_calls and turn.text_parts else "",
            }

            messages.append(turn.assistant_message)

            if not turn.tool_calls:
                final_text = "\n\n".join(turn.text_parts).strip()
                yield {
                    "type": "assistant_text",
                    "runId": run_id,
                    "text": final_text,
                }
                break

            tool_results: list[dict[str, Any]] = []

            for tu in turn.tool_calls:
                total_tool_calls += 1
                call_id = tu["id"]
                tool_name = tu["name"]
                tool_args = tu["input"]

                yield {
                    "type": "tool_call",
                    "runId": run_id,
                    "step": step_index,
                    "callId": call_id,
                    "name": tool_name,
                    "arguments": tool_args,
                }

                http_count_for_call = 0
                rpc_result: dict[str, Any] | None = None

                async for ev in worker.call_tool_stream(
                    call_id=call_id,
                    name=tool_name,
                    arguments=tool_args,
                ):
                    if ev.get("type") == "http_wire":
                        http_count_for_call += 1
                        total_http_requests += 1
                        yield {
                            "type": "http_wire",
                            "runId": run_id,
                            "step": step_index,
                            **{k: v for k, v in ev.items() if k != "type"},
                        }
                    elif ev.get("type") == "rpc_result":
                        rpc_result = ev

                ok = bool(rpc_result and rpc_result.get("ok"))
                raw_content = (
                    str(rpc_result.get("result") or "")
                    if ok and rpc_result
                    else str((rpc_result or {}).get("error") or "Unknown MCP tool error")
                )
                # Minify JSON and cap tool payload forwarded to the LLM to save tokens
                max_llm_chars = 14000 if tool_profile == "lean" else 26000
                truncated_for_llm = _compact_tool_output(raw_content, max_chars=max_llm_chars)

                prov = _extract_provenance(tool_name, raw_content) if ok else None
                if prov:
                    provenance_items.append(prov)

                yield {
                    "type": "tool_result",
                    "runId": run_id,
                    "step": step_index,
                    "callId": call_id,
                    "name": tool_name,
                    "ok": ok,
                    "durationMs": (rpc_result or {}).get("durationMs"),
                    "httpRequests": http_count_for_call,
                    "cacheHit": ok and http_count_for_call == 0,
                    "resultLength": len(raw_content),
                    "resultPreview": raw_content[:6000],
                    "provenance": prov,
                }

                tool_results.append(
                    {
                        "call_id": call_id,
                        "ok": ok,
                        "content": truncated_for_llm,
                    }
                )

            llm.append_tool_results(messages, tool_results)

            if local_step == capped_steps and not final_text:
                reached_step_limit = True
                yield {
                    "type": "step_limit_reached",
                    "runId": run_id,
                    "stepsUsed": step_index,
                    "maxStepsHardCap": MAX_STEPS_HARD_CAP,
                    "suggestedExtraSteps": min(6, max(2, MAX_STEPS_HARD_CAP - step_index)),
                    "resumeMessages": messages,
                }

        yield {
            "type": "run_complete",
            "runId": run_id,
            "provider": llm.provider_id,
            "durationMs": round((time.perf_counter() - started) * 1000, 1),
            "toolCalls": total_tool_calls,
            "httpRequests": total_http_requests,
            "inputTokens": total_input_tokens,
            "outputTokens": total_output_tokens,
            "cacheReadTokens": total_cache_read_tokens,
            "cacheWriteTokens": total_cache_write_tokens,
            "estimatedCostUsd": estimate_cost_usd(
                model_id,
                total_input_tokens,
                total_output_tokens,
                total_cache_read_tokens,
                total_cache_write_tokens,
                provider_id=llm.provider_id,
            ),
            "provenance": provenance_items,
            "reachedStepLimit": reached_step_limit,
        }
    except LLMProviderError as exc:
        yield {
            "type": "error",
            "runId": run_id,
            "message": str(exc),
        }
    except Exception as exc:
        yield {
            "type": "error",
            "runId": run_id,
            "message": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if owns_provider and llm is not None:
            try:
                await llm.aclose()
            except Exception:
                pass
        await worker.close()
