"""Curated SDMX 2.1 registry presets, starter prompts, LLM providers, and model pricing."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RegistryPreset:
    id: str
    name: str
    engine: str
    engine_label: str
    base_url: str
    badge: str
    notes: str
    sample_prompts: list[dict[str, str]]
    # A preset that is listed but cannot be picked yet; the server refuses it too.
    available: bool = True
    unavailable_note: str = ""


UAESTAT_COMING_SOON = "Coming soon: access from hosted environments is being arranged."

REGISTRY_PRESETS: list[RegistryPreset] = [
    RegistryPreset(
        id="gcc-stat",
        name="GCC-Stat (Gulf Cooperation Council)",
        engine="fusion",
        engine_label="Fusion Registry",
        base_url="https://sdmx.marsa.gccstat.org/FusionRegistry/ws/public/sdmxapi/rest",
        badge="227 bilingual EN+AR flows · No Cloudflare",
        notes=(
            "Official GCC Statistical Centre covering UAE, Saudi Arabia, Qatar, Kuwait, Bahrain, and Oman. "
            "227/236 dataflows carry bilingual English + Arabic metadata and work cleanly from Docker/cloud hosts. "
            "Switch to Arabic preview to search dataflows and codes in Arabic."
        ),
        sample_prompts=[
            {
                "label": "UAE Annual Constant GDP (GCC-Stat)",
                "prompt": (
                    "Search GCC-Stat for Annual Gross Domestic Product at Constant Prices "
                    "(GCCSTAT.ES,DF_ES_GDP_CONST_ANNU,1.0), inspect its dimensions and codes, "
                    "and retrieve the latest observations for the UAE (ARE)."
                ),
            },
            {
                "label": "List GCC economic flows",
                "prompt": (
                    "List the publishing agencies on GCC-Stat and search for dataflows related "
                    "to GDP, Consumer Prices, or National Accounts."
                ),
            },
            {
                "label": "Arabic GDP search (الناتج المحلي)",
                "prompt": (
                    "Search GCC-Stat dataflows using the Arabic query 'الناتج المحلي' and explain "
                    "what the MCP server returns."
                ),
            },
        ],
    ),
    RegistryPreset(
        id="siscc-qa-arabic",
        name="SIS-CC QA (.Stat Suite · Arabic FAO)",
        engine="stat-suite",
        engine_label=".Stat Suite (NSI WS)",
        base_url="https://nsi-qa-stable.siscc.org/rest",
        badge="Bilingual EN+AR · No Cloudflare",
        notes=(
            "Zero-Cloudflare .Stat Suite NSI Web Service with 285 flows including 10 bilingual "
            "English + Arabic FAO datasets (e.g. FAO:DF_SDG_2_1_1). Compare Legacy with PR #151 for "
            ".Stat Suite header negotiation, and use Arabic preview for Arabic search."
        ),
        sample_prompts=[
            {
                "label": "FAO Undernourishment (SDG 2.1.1)",
                "prompt": (
                    "Describe FAO,DF_SDG_2_1_1,1.0 on SIS-CC QA (.Stat Suite), inspect its dimensions, "
                    "and fetch the latest observations using query_data."
                ),
            },
            {
                "label": "Arabic search on .Stat Suite (الإنتاج)",
                "prompt": (
                    "Search SIS-CC QA dataflows for 'الإنتاج' (Arabic for Production) and report "
                    "what the MCP server returns."
                ),
            },
        ],
    ),
    RegistryPreset(
        id="fcsc-uaestat",
        name="FCSC UAEStat (UAE)",
        engine="stat-suite",
        engine_label=".Stat Suite (NSI WS v8.19)",
        base_url="https://releaseeuaestat.fcsc.gov.ae/rest",
        badge="Coming soon",
        notes=(
            "Federal Competitiveness and Statistics Centre release endpoint. "
            + UAESTAT_COMING_SOON
            + " For bilingual English + Arabic registries today, use GCC-Stat or SIS-CC QA."
        ),
        sample_prompts=[
            {
                "label": "Q1 Manufacturing GDP (EN)",
                "prompt": (
                    "Find the Quarterly GDP at Constant Prices dataflow (DF_QGDP_CON) and get "
                    "the latest UAE (AE) Manufacturing (MAN) Q1 constant-price GDP value in AED Million, "
                    "including its period, unit, and official source URL."
                ),
            },
            {
                "label": "Explore CPI & Population flows",
                "prompt": (
                    "Search UAEStat for Consumer Price Index (CPI) and Population dataflows, "
                    "and list the dimensions of the Monthly CPI flow."
                ),
            },
            {
                "label": "Arabic GDP search (الناتج المحلي)",
                "prompt": (
                    "Search UAEStat dataflows using the Arabic query 'الناتج المحلي' and report "
                    "what the MCP server returns."
                ),
            },
        ],
        available=False,
        unavailable_note=UAESTAT_COMING_SOON,
    ),
    RegistryPreset(
        id="unicef-fmr",
        name="UNICEF Data Warehouse",
        engine="fusion",
        engine_label="Fusion Registry",
        base_url="https://sdmx.data.unicef.org/ws/public/sdmxapi/rest",
        badge="Upstream reference",
        notes=(
            "UNICEF public SDMX 2.1 endpoint running Fusion Registry (structures and data) — the original "
            "reference registry for unicef-drp/sdmx-mcp. Works in every mode, with identical results "
            "in Legacy and PR #151."
        ),
        sample_prompts=[
            {
                "label": "UAE Neonatal Mortality (CME_MRM0)",
                "prompt": (
                    "Using UNICEF GLOBAL_DATAFLOW, retrieve the latest neonatal mortality rate "
                    "(CME_MRM0, total sex) for the United Arab Emirates (ARE), including its exact "
                    "value, year, unit of measure, and official SDMX URL."
                ),
            },
            {
                "label": "Compare Gulf under-5 mortality",
                "prompt": (
                    "Find the under-five mortality rate indicator in UNICEF GLOBAL_DATAFLOW and "
                    "compare the latest values across UAE (ARE), Saudi Arabia (SAU), and Qatar (QAT)."
                ),
            },
        ],
    ),
    RegistryPreset(
        id="abs-australia",
        name="ABS Australia",
        engine="stat-suite",
        engine_label=".Stat Suite (NSI WS)",
        base_url="https://data.api.abs.gov.au/rest",
        badge="Zero-Cloudflare NSO",
        notes=(
            "Australian Bureau of Statistics public .Stat Suite API. Ideal for demonstrating "
            "Legacy against PR #151 (fails with HTTP 406 in Legacy; passes 200 OK in PR #151)."
        ),
        sample_prompts=[
            {
                "label": "Australia CPI flow & dimensions",
                "prompt": (
                    "Find the Consumer Price Index (CPI) dataflow from ABS Australia, inspect its "
                    "dimensions, and retrieve the latest observation for Australia (region 50) "
                    "percentage change from previous year (measure 3, monthly frequency M) for index 30002."
                ),
            },
            {
                "label": "List agencies & search inflation",
                "prompt": (
                    "List the publishing agencies on ABS Australia and search for dataflows related "
                    "to Consumer Price Index or inflation."
                ),
            },
        ],
    ),
    RegistryPreset(
        id="siscc-demo",
        name="SIS-CC Demo (.Stat Suite)",
        engine="stat-suite",
        engine_label=".Stat Suite (NSI WS)",
        base_url="https://nsi-demo-stable.siscc.org/rest",
        badge="44 agencies · Open demo",
        notes=(
            "Official SIS-CC .Stat Suite reference demo environment. "
            "Great for testing multi-agency catalogs and 404 hierarchy negative caching."
        ),
        sample_prompts=[
            {
                "label": "Explore agencies & sample query",
                "prompt": (
                    "List the agencies available on SIS-CC Demo, search for dataflows matching 'test', "
                    "and retrieve the latest observation from AGENCY,DF_TEST_CV,1.0."
                ),
            },
        ],
    ),
]

PRESETS_BY_ID: dict[str, RegistryPreset] = {p.id: p for p in REGISTRY_PRESETS}


@dataclass(frozen=True)
class ProviderOption:
    id: str
    label: str
    short_label: str
    protocol: str  # "anthropic" | "openai"
    default_base_url: str
    key_placeholder: str
    server_env_var: str
    allow_custom_base_url: bool = False
    allow_custom_model: bool = False
    notes: str = ""


PROVIDER_OPTIONS: list[ProviderOption] = [
    ProviderOption(
        id="anthropic",
        label="Anthropic (Claude)",
        short_label="Claude",
        protocol="anthropic",
        default_base_url="https://api.anthropic.com",
        key_placeholder="sk-ant-api03-...",
        server_env_var="ANTHROPIC_API_KEY",
        notes="Native Messages API with ephemeral prompt caching (0.1x cached input reads).",
    ),
    ProviderOption(
        id="openai",
        label="OpenAI (ChatGPT / GPT-4.1)",
        short_label="OpenAI",
        protocol="openai",
        default_base_url="https://api.openai.com/v1",
        key_placeholder="sk-proj-...",
        server_env_var="OPENAI_API_KEY",
        allow_custom_model=True,
        notes="OpenAI Chat Completions API with automatic prompt caching on GPT-4.1 / GPT-4o.",
    ),
    ProviderOption(
        id="gemini",
        label="Google Gemini (OpenAI-compatible)",
        short_label="Gemini",
        protocol="openai",
        default_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        key_placeholder="AIza...",
        server_env_var="GEMINI_API_KEY",
        allow_custom_model=True,
        notes="Google AI Studio OpenAI-compatible Chat Completions endpoint.",
    ),
    ProviderOption(
        id="xai",
        label="xAI (Grok)",
        short_label="Grok",
        protocol="openai",
        default_base_url="https://api.x.ai/v1",
        key_placeholder="xai-...",
        server_env_var="XAI_API_KEY",
        allow_custom_model=True,
        notes="xAI Grok OpenAI-compatible Chat Completions endpoint.",
    ),
    ProviderOption(
        id="openrouter",
        label="OpenRouter (Multi-Model)",
        short_label="OpenRouter",
        protocol="openai",
        default_base_url="https://openrouter.ai/api/v1",
        key_placeholder="sk-or-v1-...",
        server_env_var="OPENROUTER_API_KEY",
        allow_custom_model=True,
        notes="Route to Claude, GPT, Gemini, or open-weight models using one OpenRouter key.",
    ),
    ProviderOption(
        id="ai-gateway",
        label="Vercel AI Gateway",
        short_label="AI Gateway",
        protocol="openai",
        default_base_url="https://ai-gateway.vercel.sh/v1",
        key_placeholder="vck_...",
        server_env_var="AI_GATEWAY_API_KEY",
        allow_custom_model=True,
        notes="Vercel AI Gateway OpenAI-compatible endpoint (provider/model IDs).",
    ),
    ProviderOption(
        id="openai-compatible",
        label="Custom OpenAI-Compatible (Ollama / Proxy)",
        short_label="Custom LLM",
        protocol="openai",
        default_base_url="",
        key_placeholder="Bearer token (optional for local HTTP Ollama)",
        server_env_var="OPENAI_COMPAT_API_KEY",
        allow_custom_base_url=True,
        allow_custom_model=True,
        notes="Any SSRF-validated public HTTPS /v1 endpoint, or local Ollama when HTTP is enabled.",
    ),
]

PROVIDERS_BY_ID: dict[str, ProviderOption] = {p.id: p for p in PROVIDER_OPTIONS}
ALL_PROVIDER_ENV_VARS: tuple[str, ...] = tuple(p.server_env_var for p in PROVIDER_OPTIONS)


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    cache_write_per_mtok: float
    provider: str = "anthropic"


MODEL_OPTIONS: list[ModelOption] = [
    # Anthropic (kept first so MODEL_OPTIONS[0] remains the default Anthropic model)
    ModelOption(
        id="claude-haiku-4-5-20251001",
        label="Claude Haiku 4.5 (Fast · Low cost)",
        input_per_mtok=1.00,
        output_per_mtok=5.00,
        cache_read_per_mtok=0.10,
        cache_write_per_mtok=1.25,
        provider="anthropic",
    ),
    ModelOption(
        id="claude-sonnet-4-6",
        label="Claude Sonnet 4.6 (Balanced)",
        input_per_mtok=3.00,
        output_per_mtok=15.00,
        cache_read_per_mtok=0.30,
        cache_write_per_mtok=3.75,
        provider="anthropic",
    ),
    ModelOption(
        id="claude-sonnet-4-5-20250929",
        label="Claude Sonnet 4.5",
        input_per_mtok=3.00,
        output_per_mtok=15.00,
        cache_read_per_mtok=0.30,
        cache_write_per_mtok=3.75,
        provider="anthropic",
    ),
    ModelOption(
        id="claude-opus-4-6",
        label="Claude Opus 4.6 (Deep reasoning)",
        input_per_mtok=15.00,
        output_per_mtok=75.00,
        cache_read_per_mtok=1.50,
        cache_write_per_mtok=18.75,
        provider="anthropic",
    ),
    # OpenAI
    ModelOption(
        id="gpt-4.1-mini",
        label="GPT-4.1 mini (Fast · Low cost)",
        input_per_mtok=0.40,
        output_per_mtok=1.60,
        cache_read_per_mtok=0.10,
        cache_write_per_mtok=0.40,
        provider="openai",
    ),
    ModelOption(
        id="gpt-4.1",
        label="GPT-4.1 (Balanced)",
        input_per_mtok=2.00,
        output_per_mtok=8.00,
        cache_read_per_mtok=0.50,
        cache_write_per_mtok=2.00,
        provider="openai",
    ),
    ModelOption(
        id="gpt-4o-mini",
        label="GPT-4o mini (Budget)",
        input_per_mtok=0.15,
        output_per_mtok=0.60,
        cache_read_per_mtok=0.075,
        cache_write_per_mtok=0.15,
        provider="openai",
    ),
    ModelOption(
        id="o4-mini",
        label="o4-mini (Reasoning)",
        input_per_mtok=1.10,
        output_per_mtok=4.40,
        cache_read_per_mtok=0.275,
        cache_write_per_mtok=1.10,
        provider="openai",
    ),
    # Google Gemini
    ModelOption(
        id="gemini-2.5-flash",
        label="Gemini 2.5 Flash (Fast · Low cost)",
        input_per_mtok=0.30,
        output_per_mtok=2.50,
        cache_read_per_mtok=0.075,
        cache_write_per_mtok=0.30,
        provider="gemini",
    ),
    ModelOption(
        id="gemini-2.5-pro",
        label="Gemini 2.5 Pro (Deep reasoning)",
        input_per_mtok=1.25,
        output_per_mtok=10.00,
        cache_read_per_mtok=0.31,
        cache_write_per_mtok=1.25,
        provider="gemini",
    ),
    # xAI Grok
    ModelOption(
        id="grok-3-mini",
        label="Grok 3 Mini (Fast · Low cost)",
        input_per_mtok=0.30,
        output_per_mtok=0.50,
        cache_read_per_mtok=0.075,
        cache_write_per_mtok=0.30,
        provider="xai",
    ),
    ModelOption(
        id="grok-3",
        label="Grok 3 (Balanced)",
        input_per_mtok=3.00,
        output_per_mtok=15.00,
        cache_read_per_mtok=0.75,
        cache_write_per_mtok=3.00,
        provider="xai",
    ),
    # OpenRouter
    ModelOption(
        id="openai/gpt-4.1-mini",
        label="openai/gpt-4.1-mini (Fast)",
        input_per_mtok=0.40,
        output_per_mtok=1.60,
        cache_read_per_mtok=0.10,
        cache_write_per_mtok=0.40,
        provider="openrouter",
    ),
    ModelOption(
        id="google/gemini-2.5-flash",
        label="google/gemini-2.5-flash (Fast)",
        input_per_mtok=0.30,
        output_per_mtok=2.50,
        cache_read_per_mtok=0.075,
        cache_write_per_mtok=0.30,
        provider="openrouter",
    ),
    ModelOption(
        id="anthropic/claude-sonnet-4.6",
        label="anthropic/claude-sonnet-4.6",
        input_per_mtok=3.00,
        output_per_mtok=15.00,
        cache_read_per_mtok=0.30,
        cache_write_per_mtok=3.75,
        provider="openrouter",
    ),
    # Vercel AI Gateway
    ModelOption(
        id="anthropic/claude-haiku-4.5",
        label="anthropic/claude-haiku-4.5",
        input_per_mtok=1.00,
        output_per_mtok=5.00,
        cache_read_per_mtok=0.10,
        cache_write_per_mtok=1.25,
        provider="ai-gateway",
    ),
    ModelOption(
        id="openai/gpt-4.1-mini",
        label="openai/gpt-4.1-mini",
        input_per_mtok=0.40,
        output_per_mtok=1.60,
        cache_read_per_mtok=0.10,
        cache_write_per_mtok=0.40,
        provider="ai-gateway",
    ),
    ModelOption(
        id="google/gemini-2.5-flash",
        label="google/gemini-2.5-flash",
        input_per_mtok=0.30,
        output_per_mtok=2.50,
        cache_read_per_mtok=0.075,
        cache_write_per_mtok=0.30,
        provider="ai-gateway",
    ),
    # Custom OpenAI-compatible (e.g. Ollama / LiteLLM / vLLM)
    ModelOption(
        id="qwen3:14b",
        label="qwen3:14b (Local / Custom)",
        input_per_mtok=0.0,
        output_per_mtok=0.0,
        cache_read_per_mtok=0.0,
        cache_write_per_mtok=0.0,
        provider="openai-compatible",
    ),
]

MODELS_BY_ID: dict[str, ModelOption] = {m.id: m for m in MODEL_OPTIONS}
MODELS_BY_PROVIDER_AND_ID: dict[tuple[str, str], ModelOption] = {
    (m.provider, m.id): m for m in MODEL_OPTIONS
}


def estimate_cost_usd(
    model_id: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    *,
    provider_id: str | None = None,
) -> float:
    pricing = (
        MODELS_BY_PROVIDER_AND_ID.get((provider_id, model_id)) if provider_id else None
    ) or MODELS_BY_ID.get(model_id)
    if not pricing:
        return 0.0
    cost = (
        (input_tokens / 1_000_000) * pricing.input_per_mtok
        + (output_tokens / 1_000_000) * pricing.output_per_mtok
        + (cache_read_tokens / 1_000_000) * pricing.cache_read_per_mtok
        + (cache_write_tokens / 1_000_000) * pricing.cache_write_per_mtok
    )
    return round(cost, 6)


def serialize_presets() -> list[dict]:
    # Sort UNICEF first (upstream reference), then remaining registries alphabetically by name.
    ordered = sorted(
        REGISTRY_PRESETS,
        key=lambda p: (0 if p.id == "unicef-fmr" else 1, p.name.casefold()),
    )
    return [asdict(p) for p in ordered]


def serialize_models(provider_id: str | None = None) -> list[dict]:
    if provider_id:
        return [asdict(m) for m in MODEL_OPTIONS if m.provider == provider_id]
    return [asdict(m) for m in MODEL_OPTIONS if m.provider == "anthropic"]


def serialize_providers() -> list[dict]:
    import os

    out: list[dict] = []
    for p in PROVIDER_OPTIONS:
        entry = asdict(p)
        entry["serverKeyAvailable"] = bool(os.getenv(p.server_env_var, "").strip())
        entry["models"] = [asdict(m) for m in MODEL_OPTIONS if m.provider == p.id]
        out.append(entry)
    return out
