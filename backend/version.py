"""The app's version and release notes. The top entry is the current version.

One entry per release, newest first. Notes are written for the people who use
the SDMX MCP Workbench, in plain language. `frontend/index.html`, `frontend/app.js`
and `README.md` repeat the version as text; `tests/test_workbench.py` fails if
they drift from this file.
"""

from __future__ import annotations

import re

RELEASE_NOTES: list[dict] = [
    {
        "version": "0.4.0-alpha",
        "date": "2026-12-03",
        "summary": "Arabic preview returns as a third pinned mode, and OpenAI-compatible LLM providers join Anthropic.",
        "items": [
            {
                "kind": "added",
                "text": (
                    "Arabic preview is back as a third pinned mode (commit 87249de on top of PR #151): "
                    "Unicode and Arabic-normalized search, bilingual English/Arabic labels, and automatic "
                    "Accept-Language adaptation across .Stat Suite and Fusion Registry."
                ),
            },
            {
                "kind": "added",
                "text": (
                    "Added an OpenAI-compatible Chat Completions provider alongside Anthropic Claude, "
                    "supporting OpenAI, Google Gemini, xAI Grok, OpenRouter, Vercel AI Gateway, and "
                    "SSRF-validated custom OpenAI-compatible endpoints (including local Ollama)."
                ),
            },
            {
                "kind": "changed",
                "text": (
                    "Updated the PR #151 pin to commit 6d19f18 (same-origin redirects only, tightened "
                    "CSV refusal detection, and Accept header provenance)."
                ),
            },
        ],
    },
    {
        "version": "0.3.0-alpha",
        "date": "2026-12-03",
        "summary": "Each mode now runs one pinned, unmodified version of the server code.",
        "items": [
            {
                "kind": "changed",
                "text": (
                    "Baseline is now Legacy and runs the upstream UNICEF server itself (unicef-drp/sdmx-mcp "
                    "main, commit 1fcda80), not an imitation of it built from the pull request."
                ),
            },
            {
                "kind": "changed",
                "text": (
                    "Each mode is pinned to one commit. The build and every run check the server files "
                    "byte for byte against that commit, and /healthz lists the repository and commit of each mode."
                ),
            },
            {
                "kind": "changed",
                "text": (
                    "Unit probes are now on by default, as they are in the server itself. Turning them off "
                    "is the only server setting the Workbench changes; the downloaded JSON run trace records "
                    "the server commit and settings of every run."
                ),
            },
            {
                "kind": "removed",
                "text": (
                    "Arabic preview and its Arabic starter prompts are withdrawn until that work exists as its "
                    "own branch; it will come back as a third pinned version."
                ),
            },
        ],
    },
    {
        "version": "0.2.1-alpha",
        "date": "2026-12-02",
        "summary": "The app is now called SDMX MCP Workbench, the same name as its code repository.",
        "items": [
            {
                "kind": "changed",
                "text": (
                    "Renamed from SDMX MCP Observatory to SDMX MCP Workbench in the page title, header, "
                    "help and exported run reports."
                ),
            },
            {
                "kind": "fixed",
                "text": (
                    "UNICEF and GCC-Stat are now labelled Fusion Registry, not FMR (the metadata-only "
                    "product); both serve data. The credits now give the current test counts: 404 upstream "
                    "checks on the PR #151 branch and 20 Workbench tests."
                ),
            },
            {
                "kind": "changed",
                "text": (
                    "FCSC UAEStat is shown as coming soon and cannot be selected yet. For bilingual "
                    "English and Arabic registries, use GCC-Stat or SIS-CC QA."
                ),
            },
        ],
    },
    {
        "version": "0.2.0-alpha",
        "date": "2026-12-02",
        "summary": "Three modes that show the work in order: upstream today, the submitted fix, and what comes next.",
        "items": [
            {
                "kind": "changed",
                "text": (
                    "The Mode switch now has three positions. Baseline is the upstream server as it is today. "
                    "PR #151 is exactly the fix submitted to UNICEF. Arabic preview adds Arabic search and "
                    "labels on top, which are not part of that fix."
                ),
            },
            {
                "kind": "fixed",
                "text": (
                    "On UNICEF, results no longer change depending on which request was made first. Data is "
                    "asked for the way upstream asks for it, and the newer request style is used only for "
                    "registries that refuse the old one."
                ),
            },
            {
                "kind": "fixed",
                "text": "FCSC UAEStat data queries work again in PR #151 and Arabic preview modes.",
            },
            {
                "kind": "added",
                "text": "The health check now reports the running version.",
            },
        ],
    },
    {
        "version": "0.1.0-alpha",
        "date": "2026-12-02",
        "summary": "First public alpha of the Observatory.",
        "items": [
            {
                "kind": "added",
                "text": (
                    "Six registry presets, a Baseline and Enhanced comparison, the zero-key Test Wire probe, "
                    "the live protocol and agent X-ray, and bring-your-own-key chat."
                ),
            },
        ],
    },
]

APP_VERSION: str = RELEASE_NOTES[0]["version"]

_VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.]+)?$")
_KINDS = {"added", "changed", "fixed", "removed", "security"}


def version_key(version: str) -> tuple[int, int, int]:
    match = _VERSION_RE.match(version)
    if not match:
        raise ValueError(f"'{version}' is not a semantic version.")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def validate_release_notes(notes: list[dict]) -> list[str]:
    """Problems with the notes, as readable sentences. Empty means they are valid."""
    problems: list[str] = []
    if not notes:
        return ["There are no release notes."]
    previous: tuple[int, int, int] | None = None
    for entry in notes:
        version = str(entry.get("version") or "")
        try:
            key = version_key(version)
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if previous is not None and key >= previous:
            problems.append(f"{version} is not older than the entry above it.")
        previous = key
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(entry.get("date") or "")):
            problems.append(f"{version} has no date in YYYY-MM-DD form.")
        if not str(entry.get("summary") or "").strip():
            problems.append(f"{version} has no summary.")
        items = entry.get("items") or []
        if not items:
            problems.append(f"{version} has no items.")
        for item in items:
            if item.get("kind") not in _KINDS:
                problems.append(f"{version} has an item of unknown kind '{item.get('kind')}'.")
            if not str(item.get("text") or "").strip():
                problems.append(f"{version} has an item with no text.")
    return problems
