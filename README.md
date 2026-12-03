# SDMX MCP Workbench (`v0.4.0-alpha`)

> **Experimental Alpha** — independent R&D prototype directed by **Sasi Atiyah** (Advisor, Senior IT Executive & Data Analytics Professional — [GitHub](https://github.com/sasifuadatiyah) · [LinkedIn](https://www.linkedin.com/in/sasi-atiyah/)). Not an official institutional product.
>
> **Upstream Attribution:** Built on [`unicef-drp/sdmx-mcp`](https://github.com/unicef-drp/sdmx-mcp) (MIT License), created by **Yves Jaques** (Chief, Geospatial and Computational Analytics Unit, UNICEF Innocenti) with Claude — documented in *[A Year of SDMX MCP](https://github.com/unicef-drp/sdmx-mcp/blob/main/paper/master.md)*.

A deployable, shareable web workbench for testing and demonstrating **`sdmx-mcp`** across **`.Stat Suite`** and **Fusion Registry** — with a live step-by-step **Protocol & Agent X-Ray** rail.

---

## Live Deployment

- **URL:** https://sdmx-mcp.statcodex.org *(strict BYOK mode — no server API key billed)*, hosted on Railway (`europe-west4`) with Let's Encrypt TLS.

---

## Key Capabilities

- **6 Sorted Registry Presets + Custom HTTPS URL:**
  1. **UNICEF Data Warehouse** — Fusion Registry (upstream reference, default)
  2. **ABS Australia** — `.Stat Suite` (zero-Cloudflare)
  3. **FCSC UAEStat (UAE)** — `.Stat Suite`. **Disabled since 0.2.1-alpha** and shown as "coming soon" (note below); the server refuses it too.
  4. **GCC-Stat (Gulf Cooperation Council)** — Fusion Registry (227 bilingual EN+AR flows, zero-Cloudflare)
  5. **SIS-CC Demo** — `.Stat Suite` (44 agencies, zero-Cloudflare)
  6. **SIS-CC QA (Arabic FAO)** — `.Stat Suite` (bilingual EN+AR FAO flows, zero-Cloudflare)
  - Plus SSRF-validated custom public `https://` SDMX 2.1 URLs.
- **Three modes, each running the server code of one pinned commit, unmodified** (ids in `backend/modes.py`, pins in `vendor/pins.json`):
  - **`Legacy`:** Upstream `unicef-drp/sdmx-mcp` `main` at commit `1fcda80`, unmodified.
  - **`PR #151` (default):** [Pull request #151](https://github.com/unicef-drp/sdmx-mcp/pull/151) at its head commit `6d19f18`, unmodified: `Accept` negotiation for structure calls, CSV data asked for through the URL first and through `Accept` only when a registry refuses it, same-origin-only redirects, `requestHeaders` in provenance, and `404` hierarchical codelist negative caching.
  - **`Arabic preview`:** Separate preview branch `feat/arabic-bilingual-preview` on top of PR #151 at commit `87249de`, unmodified: Unicode + Arabic-normalized tokenization, bilingual EN/AR label merging, and automatic `Accept-Language` adaptation (`en,ar` for `.Stat Suite`, omitted for Fusion Registry).
  - **How the pin is enforced:** `scripts/fetch_mcp_servers.py` downloads the files of that commit the server needs at run time (`server.py`, the `sdmx_utils.py` it imports and the `pyproject.toml` it reads for its version) plus `theme_prefixes_domain.csv` and `LICENSE` as provenance; the optional `.env` and policy files it looks for exist in none of the pinned commits and must stay absent from GitHub at the full commit hash into a fresh folder, refuses any whose SHA-256 differs from `vendor/pins.json`, and only then replaces `vendor/<mode>/` whole. The Docker build runs it. Every run's worker checks again that the folder holds exactly those files, byte for byte, with nothing extra (no `__pycache__`, no `.env`), before importing the server.
  - **What the Workbench still adds or shares:** each worker starts isolated (`python -I -B`) with a minimal environment: the registry URL, and `SDMX_DISCOVERY_UNITS=false` only if the user turns **Unit probes** off (they are on by default, as in the server). No server function is replaced. The Workbench adds wire tracing (event hooks on the server's own HTTP client; the response hook reads the body for the X-Ray preview, which the pinned servers' non-streaming requests read anyway) and its own argument check before a tool call. Third-party libraries (`fastmcp`, `httpx` and others) are the Workbench's installed versions, shared across all modes and not pinned per mode. `/healthz` lists each mode's repository and commit, whether its folder verified, and the library versions. The `vendor/<mode>/` folders are not committed.
- **Multi-Provider LLM Support (BYOK):** Anthropic Claude (native Messages API + ephemeral prompt caching) plus an OpenAI-compatible Chat Completions adapter covering **OpenAI**, **Google Gemini**, **xAI Grok**, **OpenRouter**, **Vercel AI Gateway**, and **custom SSRF-validated OpenAI-compatible endpoints** (including local Ollama when HTTP is enabled). Every provider key stays in browser `sessionStorage`, is sent per request in `X-LLM-Key` (`X-Anthropic-Key` also accepted for Anthropic), and is stripped from the isolated MCP worker environment.
- **Zero-Key Live Wire Probe (`Test Wire`):** Run live `list_agencies` + `search_dataflows` calls without an API key to inspect raw HTTP `Accept` / `Accept-Language` headers, status codes, and cache hits.
- **Token & Cost Optimization:**
  - **Lean 10-tool surface** (default, switchable to All 31 tools) cuts per-turn tool schema size by **`-63.8%`** (`20,594` → `7,458` chars) and minifies JSON tool payloads.
  - **Anthropic Prompt Caching (`ephemeral`)** caches system prompt, tool definitions, and multi-turn prefixes at `0.1×` read cost.
  - **Configurable Max Steps (1–25)** with seamless pause-and-resume (`+4`, `+8`, or custom `+N` steps without re-running prior tool calls).
  - **Persistent Session Totals:** Tracks cumulative runs, **average steps/run**, tokens (`in / out`), and estimated USD cost across registry switches.
- **Interactive Help & Onboarding:**
  - Floating **`ⓘ` tooltips** on every control that click straight into a slide-out **Help & Explainer Sidebar** with **`Simple` ↔ `Technical`** reading depth.
  - Interactive **5-step Guided Walkthrough** spotlight tour.
  - **Resizable Split Pane** (draggable center divider, double-click to reset) and **Markdown / JSON trace export**.
- **Security & Isolation:**
  - Isolated per-run `sdmx-mcp` worker subprocesses (zero cross-user global-state collisions).
  - SSRF-hardened `https://` validation for both SDMX registries and custom OpenAI-compatible LLM endpoints (blocks loopback, RFC1918, and cloud metadata IPs), SDMX path-traversal validation, BYOK (`X-LLM-Key` / `X-Anthropic-Key`, browser `sessionStorage` only), optional passcode-gated server key (`WORKBENCH_ACCESS_CODE`), security headers, and per-IP rate limiting.

---

## Multi-LLM Agentic Council Methodology

Directed by **Sasi Atiyah** (Advisor) using a **multi-LLM agentic council** orchestrated in **T3 Code** across Google Gemini, Anthropic Claude, and OpenAI Codex / xAI Grok — backed by automated unit tests (`37/37` Workbench tests + `424` `sdmx-mcp` `pytest` checks on PR #151 / `429` on Arabic preview), non-root Docker builds, and live multi-registry SDMX 2.1 wire verification.

---

## Run Locally with Docker

```bash
cd sdmx-mcp-workbench
docker build -t sdmx-mcp-workbench:latest .
docker run --rm -p 8090:8080 sdmx-mcp-workbench:latest
```

Open **http://127.0.0.1:8090**.

To enable an optional server-managed demo key protected by a passcode:

```bash
docker run --rm -p 8090:8080 \
  -e ANTHROPIC_API_KEY="sk-ant-..." \
  -e WORKBENCH_ACCESS_CODE="your-passcode" \
  sdmx-mcp-workbench:latest
```

---

## Redeploying on Railway

1. Add an entry at the top of `RELEASE_NOTES` in `backend/version.py` and update the version shown in `frontend/index.html`, `frontend/app.js` and this file's title.
2. Run the tests; `TestVersion` is the release check and fails if the notes are invalid or any of those places shows a different version.
3. Deploy, then confirm `/healthz` on the live URL reports the new version.

```bash
cd sdmx-mcp-workbench
.venv/bin/python scripts/fetch_mcp_servers.py
PYTHONPATH=. .venv/bin/python tests/test_workbench.py
railway up --ci
```

`scripts/fetch_mcp_servers.py` fills `vendor/legacy/`, `vendor/pr151/`, and `vendor/arabic/` from the commits in `vendor/pins.json`; run it once after cloning and after any pin change. To move a mode to a newer commit, change its `commit` and file hashes in `vendor/pins.json` and nothing else.

*(Also ships with `fly.toml` and `render.yaml` for Fly.io, Render, or Google Cloud Run.)*

---

## Note on FCSC UAEStat

The FCSC UAEStat preset is currently marked as coming soon (`available=False` in `backend/presets.py`) while access from hosted environments is being arranged.

From public cloud hosting, **UNICEF**, **GCC-Stat** (227 bilingual EN+AR flows), **SIS-CC QA** (`.Stat Suite` Arabic FAO), **ABS Australia**, and **SIS-CC Demo** work immediately out of the box.
