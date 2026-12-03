"""The server versions the Workbench compares.

Each mode is one exact sdmx-mcp commit, pinned in `vendor/pins.json` and fetched into
`vendor/<mode>/`. Kept free of imports so the API layer can use it without loading a
server.
"""

from __future__ import annotations

from typing import Literal

# Upstream unicef-drp/sdmx-mcp main, unmodified.
MODE_LEGACY = "legacy"
# Pull request #151, unmodified.
MODE_PR = "pr151"
# Bilingual Arabic + English preview branch on top of PR #151, unmodified.
MODE_ARABIC = "arabic"

PROTOCOL_MODES = (MODE_LEGACY, MODE_PR, MODE_ARABIC)
DEFAULT_MODE = MODE_PR

ProtocolMode = Literal["legacy", "pr151", "arabic"]


def resolve_protocol_mode(raw: str | None) -> str:
    """The mode a worker runs in. Anything unrecognised is the pull request itself."""
    mode = (raw or "").strip().lower()
    return mode if mode in PROTOCOL_MODES else DEFAULT_MODE
