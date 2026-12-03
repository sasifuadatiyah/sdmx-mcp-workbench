"""FastAPI application for the SDMX MCP Workbench."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.agent_runner import MAX_STEPS_HARD_CAP, run_agent_stream, run_registry_probe
from backend.modes import DEFAULT_MODE, ProtocolMode
from backend.pins import library_versions, public_pins, verify_server_dir
from backend.presets import (
    ALL_PROVIDER_ENV_VARS,
    MODEL_OPTIONS,
    PRESETS_BY_ID,
    PROVIDERS_BY_ID,
    serialize_models,
    serialize_presets,
    serialize_providers,
)
from backend.security import (
    SecurityError,
    SlidingWindowRateLimiter,
    _allow_insecure_http,
    resolve_provider_api_key,
    validate_llm_base_url,
    validate_sdmx_base_url,
)
from backend.version import APP_VERSION

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"

RATE_LIMIT_PER_MIN = int(os.getenv("WORKBENCH_RATE_LIMIT_PER_MIN", "20"))
_rate_limiter = SlidingWindowRateLimiter(max_requests=RATE_LIMIT_PER_MIN, window_seconds=60)

app = FastAPI(
    title="SDMX MCP Workbench",
    version=APP_VERSION,
    docs_url=None,
    redoc_url=None,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request) -> None:
    allowed, retry_after = _rate_limiter.check(_client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )


def _resolve_target_url(preset_id: str | None, custom_url: str | None) -> str:
    if preset_id and preset_id != "custom":
        preset = PRESETS_BY_ID.get(preset_id)
        if not preset:
            raise SecurityError(f"Unknown registry preset '{preset_id}'.")
        if not preset.available:
            raise SecurityError(f"{preset.name} is not available yet. {preset.unavailable_note}".strip())
        return validate_sdmx_base_url(preset.base_url)
    return validate_sdmx_base_url(custom_url or "")


def _is_loopback_http_literal(raw_url: str | None) -> bool:
    """Fast lexical check (no DNS) used only to permit keyless local Ollama when HTTP is enabled."""
    if not raw_url:
        return False
    parsed = urlparse(raw_url.strip())
    if parsed.scheme.lower() != "http":
        return False
    host = (parsed.hostname or "").strip().lower()
    return host in {"localhost", "127.0.0.1", "::1"}


class ProbeRequest(BaseModel):
    presetId: str | None = Field(default="unicef-fmr")
    customBaseUrl: str | None = Field(default=None)
    protocolMode: ProtocolMode = Field(default=DEFAULT_MODE)
    sampleQuery: str = Field(default="GDP", max_length=80)


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=12000)


class ChatStreamRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=10)
    presetId: str | None = Field(default="unicef-fmr")
    customBaseUrl: str | None = Field(default=None)
    protocolMode: ProtocolMode = Field(default=DEFAULT_MODE)
    provider: str = Field(default="anthropic", max_length=40)
    providerBaseUrl: str | None = Field(default=None, max_length=512)
    model: str = Field(default=MODEL_OPTIONS[0].id, max_length=120)
    maxSteps: int = Field(default=8, ge=1, le=MAX_STEPS_HARD_CAP)
    discoveryUnits: bool = Field(default=True)
    toolProfile: Literal["lean", "full"] = Field(default="lean")
    resumeMessages: list[dict] | None = Field(default=None, max_length=60)
    stepOffset: int = Field(default=0, ge=0, le=MAX_STEPS_HARD_CAP)


@app.get("/healthz")
async def healthz() -> JSONResponse:
    """Version, the exact sdmx-mcp commit behind each mode and the shared library versions.

    Any failure to prove a folder matches its pin (mismatch, extra file, unreadable file,
    broken pin file) answers 503.
    """
    try:
        servers = public_pins()
    except Exception as exc:  # noqa: BLE001 - a broken pin file must read as unhealthy, not 500
        return JSONResponse(
            {"status": "error", "version": APP_VERSION, "error": f"pins unreadable: {type(exc).__name__}"},
            status_code=503,
        )
    healthy = True
    for mode, info in servers.items():
        try:
            verify_server_dir(mode)
            info["verified"] = True
        except Exception:  # noqa: BLE001
            info["verified"] = False
            healthy = False
    try:
        libraries: dict[str, str] | str = library_versions()
    except Exception as exc:  # noqa: BLE001
        libraries = f"unreadable: {type(exc).__name__}"
        healthy = False
    body = {
        "status": "ok" if healthy else "error",
        "version": APP_VERSION,
        "servers": servers,
        "libraries": libraries,
    }
    return JSONResponse(body, status_code=200 if healthy else 503)


@app.get("/api/config")
async def get_config() -> dict:
    has_any_server_key = any(bool(os.getenv(env_var, "").strip()) for env_var in ALL_PROVIDER_ENV_VARS)
    has_anthropic_key = bool(os.getenv("ANTHROPIC_API_KEY", "").strip())
    requires_passcode = has_any_server_key and bool(os.getenv("WORKBENCH_ACCESS_CODE", "").strip())
    return {
        "appVersion": APP_VERSION,
        "releaseChannel": "Alpha",
        "author": "Sasi Atiyah",
        "authorRole": "Advisor · Senior IT Executive & Data Analytics Professional",
        "authorLinks": {
            "github": "https://github.com/sasifuadatiyah",
            "linkedin": "https://www.linkedin.com/in/sasi-atiyah/",
        },
        "upstream": {
            "name": "unicef-drp/sdmx-mcp",
            "url": "https://github.com/unicef-drp/sdmx-mcp",
            "paperUrl": "https://github.com/unicef-drp/sdmx-mcp/blob/main/paper/master.md",
            "license": "MIT",
        },
        "presets": serialize_presets(),
        "providers": serialize_providers(),
        "models": serialize_models(),
        "auth": {
            "byokSupported": True,
            "serverKeyAvailable": has_anthropic_key or has_any_server_key,
            "serverKeyRequiresPasscode": requires_passcode,
        },
        "limits": {
            "rateLimitPerMinute": RATE_LIMIT_PER_MIN,
            "maxSteps": MAX_STEPS_HARD_CAP,
        },
    }


@app.post("/api/probe")
async def probe_registry(body: ProbeRequest, request: Request) -> JSONResponse:
    _enforce_rate_limit(request)
    try:
        base_url = _resolve_target_url(body.presetId, body.customBaseUrl)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = await run_registry_probe(
        base_url=base_url,
        protocol_mode=body.protocolMode,
        sample_query=body.sampleQuery.strip() or "GDP",
    )
    return JSONResponse(result)


@app.post("/api/chat/stream")
async def chat_stream(
    body: ChatStreamRequest,
    request: Request,
    x_llm_key: str | None = Header(default=None, alias="X-LLM-Key"),
    x_anthropic_key: str | None = Header(default=None, alias="X-Anthropic-Key"),
    x_access_code: str | None = Header(default=None, alias="X-Access-Code"),
) -> StreamingResponse:
    _enforce_rate_limit(request)

    provider_id = (body.provider or "anthropic").strip().lower()
    provider_meta = PROVIDERS_BY_ID.get(provider_id)
    if not provider_meta:
        raise HTTPException(status_code=400, detail=f"Unknown LLM provider '{provider_id}'.")

    # Who is asking comes first: an unauthenticated request never reaches the
    # DNS lookups that validating target URLs perform.
    byok_key = x_llm_key or (x_anthropic_key if provider_id == "anthropic" else None)
    allow_keyless = (
        provider_meta.allow_custom_base_url
        and _allow_insecure_http()
        and _is_loopback_http_literal(body.providerBaseUrl)
    )
    try:
        api_key, auth_source = resolve_provider_api_key(
            provider_id=provider_meta.id,
            provider_label=provider_meta.label,
            server_env_var=provider_meta.server_env_var,
            byok_key=byok_key,
            access_code=x_access_code,
            allow_keyless=allow_keyless,
        )
    except SecurityError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    # Custom LLM base URL is only honored for the custom OpenAI-compatible provider,
    # and is strictly SSRF-validated so a caller can never divert a built-in provider key.
    resolved_provider_base_url: str | None = None
    if provider_meta.allow_custom_base_url:
        try:
            resolved_provider_base_url = validate_llm_base_url(body.providerBaseUrl or "")
        except SecurityError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif body.providerBaseUrl and body.providerBaseUrl.strip():
        raise HTTPException(
            status_code=400,
            detail=f"Custom base URL is only supported for the 'openai-compatible' provider, not '{provider_id}'.",
        )

    model_id = body.model.strip()
    if not model_id:
        raise HTTPException(status_code=400, detail="Model ID is required.")

    try:
        base_url = _resolve_target_url(body.presetId, body.customBaseUrl)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    history_dicts = [m.model_dump() for m in body.history]

    async def event_generator():
        async for event in run_agent_stream(
            prompt=body.prompt.strip(),
            history=history_dicts,
            base_url=base_url,
            protocol_mode=body.protocolMode,
            model_id=model_id,
            api_key=api_key,
            auth_source=auth_source,
            provider_id=provider_meta.id,
            provider_base_url=resolved_provider_base_url,
            max_steps=body.maxSteps,
            discovery_units=body.discoveryUnits,
            tool_profile=body.toolProfile,
            resume_messages=body.resumeMessages,
            step_offset=body.stepOffset,
        ):
            payload = json.dumps(event, ensure_ascii=False, default=str)
            yield f"data: {payload}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def serve_index() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "index.html"))
