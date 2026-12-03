"""Download each pinned sdmx-mcp commit into vendor/<mode>/ and verify it byte for byte.

Usage (from the repository root):
    python scripts/fetch_mcp_servers.py

Reads vendor/pins.json. For every mode it downloads each listed file from
raw.githubusercontent.com at the pinned full commit hash into a fresh temporary folder,
checks each SHA-256 against the pin and the folder's exact contents, and only then
replaces vendor/<mode>/ as a whole, so no stale or extra file survives. Any mismatch or
download failure exits non-zero, so a Docker build that runs this script cannot produce
an image with other code.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

import httpx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import pins as pins_module  # noqa: E402


def fetch_mode(client: httpx.Client, mode: str, pin: dict) -> None:
    target = pins_module.server_dir(mode)
    staging_root = Path(tempfile.mkdtemp(prefix=f".{mode}-", dir=pins_module.VENDOR_DIR))
    try:
        staged = staging_root / mode
        staged.mkdir()
        for filename, expected in pin["files"].items():
            url = pins_module.raw_url(pin, filename)
            response = client.get(url)
            if response.status_code != 200:
                raise SystemExit(f"FAIL {mode}: {url} returned HTTP {response.status_code}")
            actual = hashlib.sha256(response.content).hexdigest()
            if actual != expected:
                raise SystemExit(
                    f"FAIL {mode}: {filename} from {pin['repo']}@{pin['commit']} has SHA-256 "
                    f"{actual}, pin says {expected}"
                )
            (staged / filename).write_bytes(response.content)
        # Check the staged folder exactly as the worker will, then swap it in whole.
        original_vendor = pins_module.VENDOR_DIR
        pins_module.VENDOR_DIR = staging_root
        try:
            pins_module.verify_server_dir(mode)
        finally:
            pins_module.VENDOR_DIR = original_vendor
        # Move the old folder aside, move the new one in, and put the old one back if that
        # fails. Between the two renames the mode briefly has no folder; run this at build
        # time or with the app stopped. If even the restore fails, the old folder is kept
        # as vendor/.<mode>.rescued-* rather than deleted.
        backup = staging_root / f"{mode}.previous"
        if target.exists():
            target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            if backup.exists():
                try:
                    backup.rename(target)
                except OSError:
                    rescued = pins_module.VENDOR_DIR / f".{mode}.rescued-{staging_root.name}"
                    backup.rename(rescued)
                    print(f"FAIL {mode}: could not restore; old folder kept at {rescued}", file=sys.stderr)
            raise
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)
    pins_module.verify_server_dir(mode)


def main() -> int:
    pins = pins_module.load_pins()
    with httpx.Client(timeout=60.0, follow_redirects=False) as client:
        for mode, pin in pins.items():
            fetch_mode(client, mode, pin)
            print(f"ok   {mode}: {pin['repo']}@{pin['commit']} ({len(pin['files'])} files, exact folder verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
