"""The exact sdmx-mcp commit each Workbench mode runs, and the check that proves it.

`vendor/pins.json` names, per mode, a GitHub repository, a full commit hash and the
SHA-256 of every file taken from that commit. `scripts/fetch_mcp_servers.py` downloads
those files into `vendor/<mode>/`; the build and every worker start call
`verify_server_dir`, which refuses a folder whose files differ from the pin in any byte.

Kept free of third-party imports so the API layer and the build can both use it.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
VENDOR_DIR = ROOT / "vendor"
PINS_FILE = VENDOR_DIR / "pins.json"


class PinMismatchError(RuntimeError):
    """A vendored server folder is missing a file or holds a file that differs from its pin."""


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_FILENAME = re.compile(r"^[A-Za-z0-9_.-]+$")
# Every mode pins exactly these files from its commit. The server imports sdmx_utils.py and reads
# pyproject.toml (its version); theme_prefixes_domain.csv and LICENSE are kept as provenance.
REQUIRED_FILES = frozenset({"server.py", "sdmx_utils.py", "pyproject.toml", "theme_prefixes_domain.csv", "LICENSE"})


def load_pins() -> dict[str, dict[str, Any]]:
    """Read vendor/pins.json and refuse it unless it pins exactly the Workbench's modes, well formed."""
    from backend.modes import PROTOCOL_MODES

    raw = json.loads(PINS_FILE.read_text(encoding="utf-8"))
    pins = {mode: pin for mode, pin in raw.items() if not mode.startswith("_")}
    if set(pins) != set(PROTOCOL_MODES):
        raise PinMismatchError(f"vendor/pins.json pins {sorted(pins)}, expected {sorted(PROTOCOL_MODES)}.")
    for mode, pin in pins.items():
        files = pin.get("files") if isinstance(pin, dict) else None
        if (
            not isinstance(files, dict)
            or set(files) != REQUIRED_FILES
            or not _REPO.fullmatch(str(pin.get("repo", "")))
            or not _COMMIT.fullmatch(str(pin.get("commit", "")))
            or not all(_FILENAME.fullmatch(name) and _SHA256.fullmatch(str(h)) for name, h in files.items())
        ):
            raise PinMismatchError(f"vendor/pins.json entry '{mode}' is malformed.")
    return pins


def server_dir(mode: str) -> Path:
    return VENDOR_DIR / mode


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def raw_url(pin: dict[str, Any], filename: str) -> str:
    return f"https://raw.githubusercontent.com/{pin['repo']}/{pin['commit']}/{filename}"


def commit_url(pin: dict[str, Any]) -> str:
    return f"https://github.com/{pin['repo']}/commit/{pin['commit']}"


def verify_server_dir(mode: str) -> Path:
    """Return the folder for `mode` after checking it holds exactly the pinned files, byte for byte.

    Any extra entry is refused too: a `__pycache__` (compiled code Python could run instead
    of the source), a `.env` (which the server loads from its own folder) or any other file.
    """
    try:
        pins = load_pins()
        if mode not in pins:
            raise PinMismatchError(f"No pinned sdmx-mcp commit for mode '{mode}'.")
        pin = pins[mode]
        folder = server_dir(mode)
        problems: list[str] = []
        if not folder.is_dir():
            raise PinMismatchError(f"vendor/{mode} does not exist. Run: python scripts/fetch_mcp_servers.py")
        expected_names = set(pin["files"])
        for entry in sorted(folder.iterdir()):
            if entry.name not in expected_names or not entry.is_file() or entry.is_symlink():
                problems.append(f"unexpected entry {entry.name}")
        for filename, expected in pin["files"].items():
            path = folder / filename
            if not path.is_file():
                problems.append(f"{filename} is missing")
                continue
            actual = sha256_of(path)
            if actual != expected:
                problems.append(f"{filename} has SHA-256 {actual}, pin says {expected}")
    except PinMismatchError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PinMismatchError(f"Could not verify vendor/{mode}: {type(exc).__name__}: {exc}") from exc
    if problems:
        raise PinMismatchError(
            f"vendor/{mode} is not {pin['repo']}@{pin['commit']}: "
            + "; ".join(problems)
            + ". Run: python scripts/fetch_mcp_servers.py"
        )
    return folder


def worker_env(*, base_url: str, mode: str) -> dict[str, str]:
    """The whole environment a worker gets: nothing inherited that could change server behaviour.

    No `SDMX_*` setting is passed except the registry URL, so each pinned server runs with its
    own defaults. Only what Python and TLS need to start is copied from the parent.
    """
    import os

    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SSL_CERT_FILE", "SSL_CERT_DIR", "SYSTEMROOT")
    env = {name: os.environ[name] for name in keep if name in os.environ}
    env.update(
        {
            "SDMX_BASE_URL": base_url,
            "WORKBENCH_PROTOCOL_MODE": mode,
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    return env


SHARED_LIBRARIES = ("fastmcp", "mcp", "httpx", "cachetools", "defusedxml", "python-dotenv")


def library_versions() -> dict[str, str]:
    """Installed versions of the libraries every pinned server imports. They are shared, not pinned per mode."""
    from importlib.metadata import PackageNotFoundError, version

    out: dict[str, str] = {}
    for name in SHARED_LIBRARIES:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = "not installed"
    return out


def public_pins() -> dict[str, dict[str, str]]:
    """What /healthz shows: each mode's repository and commit, so anyone can check it on GitHub."""
    return {
        mode: {"repo": pin["repo"], "commit": pin["commit"], "url": commit_url(pin)}
        for mode, pin in load_pins().items()
    }
