---
phase: Deployed alpha (0.4.0-alpha live on Railway at sdmx-mcp.statcodex.org)
version: 0.4.0-alpha
next: "Re-enable FCSC UAEStat when access from hosted environments is arranged."
waiting_on: []
updated: 2026-12-03
---

# SDMX MCP Workbench (sdmx-mcp-workbench) — Status

Repository: <https://github.com/sasifuadatiyah/sdmx-mcp-workbench> (upstream MIT `LICENSE` is pinned in all three mode folders).

## Deployment

- **Live URL:** `https://sdmx-mcp.statcodex.org`, strict BYOK mode, hosted on Railway with Let's Encrypt TLS.

## Completed

- **v0.4.0-alpha (2026-12-03):**
  - **Arabic preview restored as a 3rd pinned mode** (`vendor/pins.json` → `sasifuadatiyah/sdmx-mcp` branch `feat/arabic-bilingual-preview` @ `87249de`): Unicode + Arabic-normalized tokenization, bilingual EN/AR label merging, and automatic `Accept-Language` adaptation (`en,ar` for `.Stat Suite`, omitted for Fusion Registry). Arabic starter prompts restored.
  - **Multi-provider LLM support:** provider interface in `backend/agent_runner.py` with an OpenAI-compatible Chat Completions adapter alongside Anthropic Claude, supporting OpenAI, Google Gemini, xAI Grok, OpenRouter, Vercel AI Gateway, and SSRF-validated custom OpenAI-compatible endpoints (including local Ollama when HTTP is enabled). Provider dropdown, per-provider models & pricing, `X-LLM-Key` header (with `X-Anthropic-Key` fallback), and every provider env var stripped from MCP worker subprocesses.
- **v0.3.0-alpha (2026-12-03):** Pinned, unmodified `Legacy` (`1fcda80`) and `PR #151` (`6d19f18`) modes verified byte-for-byte via `vendor/pins.json` and `scripts/fetch_mcp_servers.py`, unit probes on by default, `/healthz` pin + library reporting.
- **v0.2.1-alpha (2026-12-02):** Renamed to SDMX MCP Workbench, UNICEF and GCC-Stat labelled Fusion Registry, FCSC UAEStat disabled as "coming soon" and refused server-side.
- **v0.2.0-alpha (2026-12-02):** Three-mode switcher, `/healthz` version reporting, release notes in `backend/version.py`.
- **v0.1.0-alpha (2026-12-02):** 6 sorted registries, zero-key `Test Wire` probe, lean 10-tool surface + Anthropic prompt caching, configurable max steps with resume, session totals, resizable split pane, help drawer and walkthrough, SSRF and path-traversal guards, MIT upstream attribution.

## Verification

- `scripts/fetch_mcp_servers.py`: `legacy` (`1fcda80`), `pr151` (`6d19f18`), and `arabic` (`87249de`) downloaded from GitHub and verified (5 files each, exact folder match).
- `PYTHONPATH=. .venv/bin/python tests/test_workbench.py`: **37/37 passed** on 3 Dec 2026.
- Upstream PR #151 (`sasifuadatiyah/sdmx-mcp` @ `6d19f18`): **424/424 pytest checks passed**; Arabic preview branch (`feat/arabic-bilingual-preview` @ `87249de`): **429/429 pytest checks passed**.
- Live production (`https://sdmx-mcp.statcodex.org`): `/healthz` returns `200 OK` (`v0.4.0-alpha`, all 3 pinned modes verified), `/api/config` returns all 7 LLM providers, and GCC-Stat Arabic probe (`الناتج المحلي`) returns 5 dataflows in `arabic` mode vs 0 in `pr151`.
