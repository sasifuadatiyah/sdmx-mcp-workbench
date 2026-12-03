"""Unit & integration tests for SDMX MCP Workbench security, auth, and API endpoints."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.agent_runner import (
    OpenAICompatibleProvider,
    LLMProviderError,
    build_llm_provider,
)
from backend.app import app
from backend.modes import DEFAULT_MODE, PROTOCOL_MODES, resolve_protocol_mode
from backend.pins import PinMismatchError, load_pins, verify_server_dir, worker_env
from backend.presets import ALL_PROVIDER_ENV_VARS, PROVIDERS_BY_ID, estimate_cost_usd
from backend.version import APP_VERSION, RELEASE_NOTES, validate_release_notes
from backend.security import (
    SecurityError,
    SlidingWindowRateLimiter,
    resolve_anthropic_api_key,
    resolve_provider_api_key,
    validate_llm_base_url,
    validate_sdmx_base_url,
    validate_tool_arguments,
)


class TestSecurityGuards(unittest.TestCase):
    def test_rejects_http_loopback_private_and_metadata_urls(self) -> None:
        bad_urls = [
            "http://sdmx.data.unicef.org/rest",
            "https://127.0.0.1/rest",
            "https://169.254.169.254/latest/meta-data",
            "https://10.0.0.5/rest",
            "https://localhost/rest",
            "https://user:pass@sdmx.example.org/rest",
            "https://sdmx.example.org/rest?foo=bar",
            "ftp://sdmx.example.org/rest",
        ]
        for url in bad_urls:
            with self.subTest(url=url):
                with self.assertRaises(SecurityError):
                    validate_sdmx_base_url(url, resolve_dns=False)

    def test_accepts_public_https_url_and_strips_trailing_slash(self) -> None:
        cleaned = validate_sdmx_base_url(
            "https://data.api.abs.gov.au/rest/",
            resolve_dns=False,
        )
        self.assertEqual(cleaned, "https://data.api.abs.gov.au/rest")

    def test_allowed_hosts_enforced_when_configured(self) -> None:
        with patch.dict(os.environ, {"WORKBENCH_ALLOWED_HOSTS": "data.api.abs.gov.au"}):
            self.assertEqual(
                validate_sdmx_base_url("https://data.api.abs.gov.au/rest", resolve_dns=False),
                "https://data.api.abs.gov.au/rest",
            )
            with self.assertRaises(SecurityError):
                validate_sdmx_base_url("https://nsi-demo-stable.siscc.org/rest", resolve_dns=False)

    def test_blocks_path_traversal_in_tool_arguments(self) -> None:
        with self.assertRaises(SecurityError):
            validate_tool_arguments(
                "get_flow_structure",
                {"flowRef": "ORG,DATAFLOW,1.0/../../other"},
            )
        with self.assertRaises(SecurityError):
            validate_tool_arguments("list_hierarchical_codelists", {"agency": "../other"})
        # Valid SDMX references pass
        validate_tool_arguments("get_flow_structure", {"flowRef": "FCSA,DF_QGDP_CON,1.8.0"})
        validate_tool_arguments("get_flow_structure", {"flowRef": "UNICEF/GLOBAL_DATAFLOW/1.0"})
        validate_tool_arguments("list_hierarchical_codelists", {"agency": "FCSA"})

    def test_byok_and_passcode_key_resolution(self) -> None:
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "", "WORKBENCH_ACCESS_CODE": ""}, clear=False):
            key, src = resolve_anthropic_api_key(byok_key="sk-ant-api03-1234567890abcdef", access_code=None)
            self.assertEqual(src, "byok")
            self.assertEqual(key, "sk-ant-api03-1234567890abcdef")

            with self.assertRaises(SecurityError):
                resolve_anthropic_api_key(byok_key=None, access_code=None)

        with patch.dict(
            os.environ,
            {"ANTHROPIC_API_KEY": "sk-ant-server-secret-key", "WORKBENCH_ACCESS_CODE": "fcsc-demo-2026"},
            clear=False,
        ):
            # Missing or wrong passcode rejected
            with self.assertRaises(SecurityError):
                resolve_anthropic_api_key(byok_key=None, access_code="wrong")
            # Correct passcode grants server key
            key, src = resolve_anthropic_api_key(byok_key=None, access_code="fcsc-demo-2026")
            self.assertEqual(src, "server")
            self.assertEqual(key, "sk-ant-server-secret-key")
            # BYOK still takes precedence even without passcode
            key, src = resolve_anthropic_api_key(byok_key="sk-ant-byok-1234567890", access_code=None)
            self.assertEqual(src, "byok")
            self.assertEqual(key, "sk-ant-byok-1234567890")

    def test_rate_limiter_enforces_window(self) -> None:
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
        self.assertEqual(limiter.check("1.2.3.4")[0], True)
        self.assertEqual(limiter.check("1.2.3.4")[0], True)
        allowed, retry = limiter.check("1.2.3.4")
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry, 1)


class TestVersion(unittest.TestCase):
    """The release check: run before every deploy."""

    def test_release_notes_are_valid_and_the_top_entry_is_the_version(self) -> None:
        self.assertEqual(validate_release_notes(RELEASE_NOTES), [])
        self.assertEqual(APP_VERSION, RELEASE_NOTES[0]["version"])

    def test_validation_catches_bad_notes(self) -> None:
        good = {"version": "0.3.0", "date": "2027-01-01", "summary": "s", "items": [{"kind": "added", "text": "t"}]}
        self.assertEqual(validate_release_notes([good]), [])
        self.assertTrue(validate_release_notes([]))
        self.assertTrue(validate_release_notes([{**good, "version": "three"}]))
        self.assertTrue(validate_release_notes([{**good, "date": "1 Jan"}]))
        self.assertTrue(validate_release_notes([{**good, "items": []}]))
        self.assertTrue(validate_release_notes([{**good, "items": [{"kind": "new", "text": "t"}]}]))
        older_first = [{**good, "version": "0.2.0"}, good]
        self.assertTrue(validate_release_notes(older_first))

    def test_every_place_that_shows_the_version_shows_the_current_one(self) -> None:
        root = Path(__file__).resolve().parent.parent
        shown = re.compile(r"v\d+\.\d+\.\d+-alpha")
        for relative in ("frontend/index.html", "frontend/app.js", "README.md"):
            with self.subTest(file=relative):
                found = set(shown.findall((root / relative).read_text(encoding="utf-8")))
                self.assertEqual(found, {f"v{APP_VERSION}"})

    def test_config_reports_the_version(self) -> None:
        self.assertEqual(TestClient(app).get("/api/config").json()["appVersion"], APP_VERSION)


class TestProtocolModes(unittest.TestCase):
    """Legacy (upstream main), PR #151, and Arabic preview — each one exact pinned commit."""

    def test_there_are_exactly_three_modes_and_the_default_is_the_pull_request(self) -> None:
        self.assertEqual(PROTOCOL_MODES, ("legacy", "pr151", "arabic"))
        self.assertEqual(DEFAULT_MODE, "pr151")
        self.assertEqual(set(load_pins()), set(PROTOCOL_MODES))

    def test_unknown_or_retired_mode_names_resolve_to_the_pull_request(self) -> None:
        for raw in (None, "", "enhanced", "baseline", "bilingual", "pr1", "nonsense"):
            with self.subTest(raw=raw):
                self.assertEqual(resolve_protocol_mode(raw), "pr151")
        self.assertEqual(resolve_protocol_mode(" Legacy "), "legacy")
        self.assertEqual(resolve_protocol_mode(" Arabic "), "arabic")

    def test_api_rejects_a_mode_that_is_not_pinned(self) -> None:
        client = TestClient(app)
        for mode in ("enhanced", "baseline", "bilingual"):
            with self.subTest(mode=mode):
                r = client.post("/api/probe", json={"presetId": "abs-australia", "protocolMode": mode})
                self.assertEqual(r.status_code, 422)


class TestPinnedServers(unittest.TestCase):
    """Each mode's folder must be the pinned commit byte for byte, and the worker loads only that."""

    ROOT = Path(__file__).resolve().parent.parent

    def test_legacy_pr151_and_arabic_pins_match_their_exact_commits(self) -> None:
        pins = load_pins()
        self.assertEqual(pins["legacy"]["repo"], "unicef-drp/sdmx-mcp")
        self.assertEqual(pins["legacy"]["commit"], "1fcda807df457e60236b6497f1bf0ca701b9bc36")
        self.assertEqual(pins["pr151"]["commit"], "6d19f187e22dc7f57a64549d8c0a755dd3045bca")
        self.assertEqual(pins["arabic"]["commit"], "87249ded66fee126e152203ca2848d31c533e51d")
        for mode, pin in pins.items():
            self.assertRegex(pin["commit"], r"^[0-9a-f]{40}$", mode)
            self.assertIn("server.py", pin["files"], mode)
            self.assertIn("LICENSE", pin["files"], mode)

    def test_each_folder_matches_its_pin(self) -> None:
        for mode in PROTOCOL_MODES:
            with self.subTest(mode=mode):
                verify_server_dir(mode)

    def test_a_single_changed_byte_or_missing_file_is_refused(self) -> None:
        import backend.pins as pins_module

        with tempfile.TemporaryDirectory() as tmp:
            fake_vendor = Path(tmp)
            shutil.copytree(pins_module.server_dir("legacy"), fake_vendor / "legacy")
            with patch.object(pins_module, "VENDOR_DIR", fake_vendor):
                pins_module.verify_server_dir("legacy")
                server_py = fake_vendor / "legacy" / "server.py"
                data = bytearray(server_py.read_bytes())
                data[-1] ^= 1
                server_py.write_bytes(bytes(data))
                with self.assertRaises(PinMismatchError):
                    pins_module.verify_server_dir("legacy")
                server_py.unlink()
                with self.assertRaises(PinMismatchError):
                    pins_module.verify_server_dir("legacy")

    def test_any_extra_entry_is_refused(self) -> None:
        """Compiled caches, a .env the server would load, or any other file make the folder untrusted."""
        import backend.pins as pins_module

        for extra in ("__pycache__/server.cpython-312.pyc", ".env", "notes.txt"):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                fake_vendor = Path(tmp)
                shutil.copytree(pins_module.server_dir("pr151"), fake_vendor / "pr151")
                path = fake_vendor / "pr151" / extra
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("SDMX_DISCOVERY_UNITS=false\n", encoding="utf-8")
                with patch.object(pins_module, "VENDOR_DIR", fake_vendor):
                    with self.assertRaises(PinMismatchError):
                        pins_module.verify_server_dir("pr151")

    def test_healthz_answers_503_when_a_folder_or_the_pin_file_is_wrong(self) -> None:
        import backend.pins as pins_module

        client = TestClient(app)
        with tempfile.TemporaryDirectory() as tmp:
            fake_vendor = Path(tmp)
            shutil.copy(pins_module.PINS_FILE, fake_vendor / "pins.json")
            for mode in PROTOCOL_MODES:
                shutil.copytree(pins_module.server_dir(mode), fake_vendor / mode)
            (fake_vendor / "legacy" / ".env").write_text("X=1\n", encoding="utf-8")
            with patch.object(pins_module, "VENDOR_DIR", fake_vendor):
                r = client.get("/healthz")
            self.assertEqual(r.status_code, 503)
            self.assertFalse(r.json()["servers"]["legacy"]["verified"])
            self.assertTrue(r.json()["servers"]["pr151"]["verified"])
        with patch("backend.app.public_pins", side_effect=ValueError("broken")):
            self.assertEqual(client.get("/healthz").status_code, 503)

    def test_worker_environment_is_minimal_and_keeps_server_defaults(self) -> None:
        from backend.agent_runner import IsolatedMCPWorker

        noisy = {
            **{env_var: f"secret-{env_var}" for env_var in ALL_PROVIDER_ENV_VARS},
            "WORKBENCH_ACCESS_CODE": "pass",
            "SDMX_MAX_ROWS": "1",
            "SDMX_DISCOVERY_POLICY_JSON": "{}",
            "PYTHONPATH": "/somewhere/else",
        }
        with patch.dict(os.environ, noisy, clear=False):
            on = IsolatedMCPWorker(base_url="https://x.example/rest", protocol_mode="legacy").build_env()
            off = IsolatedMCPWorker(
                base_url="https://x.example/rest", protocol_mode="legacy", discovery_units=False
            ).build_env()
        for env in (on, off):
            for key in noisy:
                self.assertNotIn(key, env)
            self.assertEqual(env["SDMX_BASE_URL"], "https://x.example/rest")
            self.assertEqual(env["WORKBENCH_PROTOCOL_MODE"], "legacy")
        self.assertEqual(sorted(k for k in on if k.startswith("SDMX_")), ["SDMX_BASE_URL"])
        self.assertEqual(off["SDMX_DISCOVERY_UNITS"], "false")

    def test_a_manifest_missing_a_mode_or_malformed_is_refused_and_unhealthy(self) -> None:
        import backend.pins as pins_module

        good = json.loads(pins_module.PINS_FILE.read_text(encoding="utf-8"))
        broken_variants = {
            "missing pr151": {k: v for k, v in good.items() if k != "pr151"},
            "empty": {},
            "short commit": {**good, "legacy": {**good["legacy"], "commit": "1fcda80"}},
            "missing pyproject.toml": {
                **good,
                "legacy": {
                    **good["legacy"],
                    "files": {k: v for k, v in good["legacy"]["files"].items() if k != "pyproject.toml"},
                },
            },
            "path in filename": {
                **good,
                "legacy": {**good["legacy"], "files": {**good["legacy"]["files"], "../x": "0" * 64}},
            },
        }
        client = TestClient(app)
        for name, manifest in broken_variants.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                pins_file = Path(tmp) / "pins.json"
                pins_file.write_text(json.dumps(manifest), encoding="utf-8")
                with patch.object(pins_module, "PINS_FILE", pins_file):
                    with self.assertRaises(PinMismatchError):
                        pins_module.load_pins()
                    self.assertEqual(client.get("/healthz").status_code, 503)

    def test_fetch_keeps_the_old_folder_when_the_swap_fails(self) -> None:
        """If moving the new folder in fails, the previous verified folder is put back, not lost."""
        import httpx
        import importlib.util

        import backend.pins as pins_module

        spec = importlib.util.spec_from_file_location("fetch_mcp_servers", self.ROOT / "scripts" / "fetch_mcp_servers.py")
        fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fetch)
        pin = load_pins()["legacy"]
        real_folder = pins_module.server_dir("legacy")

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=(real_folder / request.url.path.rsplit("/", 1)[-1]).read_bytes())

        with tempfile.TemporaryDirectory() as tmp:
            fake_vendor = Path(tmp)
            shutil.copytree(real_folder, fake_vendor / "legacy")
            marker = (fake_vendor / "legacy" / "server.py").stat().st_ino
            real_rename = Path.rename

            def failing_rename(self: Path, target: Path) -> Path:
                if self.name == "legacy" and Path(target).parent == fake_vendor:
                    raise OSError("injected failure moving the new folder in")
                return real_rename(self, target)

            with patch.object(pins_module, "VENDOR_DIR", fake_vendor), patch.object(Path, "rename", failing_rename):
                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    with self.assertRaises(OSError):
                        fetch.fetch_mode(client, "legacy", pin)
            # The original folder (same inode) is back in place and still verifies.
            self.assertEqual((fake_vendor / "legacy" / "server.py").stat().st_ino, marker)
            with patch.object(pins_module, "VENDOR_DIR", fake_vendor):
                pins_module.verify_server_dir("legacy")
            self.assertEqual(sorted(p.name for p in fake_vendor.iterdir()), ["legacy"])

    def test_each_server_reads_its_own_pinned_version(self) -> None:
        """pyproject.toml is pinned, so the server reports its commit's version, not 'unknown'."""
        import tomllib

        probe = "import json; import backend.mcp_worker as w; print(json.dumps(w.server._read_pyproject_version()))"
        for mode in PROTOCOL_MODES:
            with self.subTest(mode=mode):
                out = subprocess.run(
                    [sys.executable, "-B", "-c", probe], capture_output=True, text=True, cwd=self.ROOT,
                    env=worker_env(base_url="https://sdmx.example/rest", mode=mode), timeout=60,
                )
                self.assertEqual(out.returncode, 0, out.stderr[-600:])
                pyproject = tomllib.loads((self.ROOT / "vendor" / mode / "pyproject.toml").read_text("utf-8"))
                self.assertEqual(json.loads(out.stdout.strip().splitlines()[-1]), pyproject["project"]["version"])
                self.assertNotEqual(pyproject["project"]["version"], "unknown")

    def test_trace_hooks_do_not_change_what_the_server_receives(self) -> None:
        """Same mocked responses with and without the worker's hooks: identical status, headers, body, redirects."""
        probe = r'''
import asyncio, json
import httpx
import backend.mcp_worker as w

def handler(request):
    if request.url.path == "/old":
        return httpx.Response(302, headers={"Location": "https://reg.example/new"})
    if request.url.path == "/csv":
        return httpx.Response(200, headers={"Content-Type": "text/csv"}, content=b"A,B\n" + b"x" * 5000)
    return httpx.Response(406, headers={"Content-Type": "text/plain"}, content=b"Not Acceptable")

async def fetch_all(client):
    out = []
    for path in ("/csv", "/old", "/refused"):
        r = await client.get("https://reg.example" + path)
        out.append([r.status_code, r.headers.get("content-type"), r.text, str(r.url), len(r.history)])
    return out

async def main():
    results = {}
    for redirects in (False, True):
        plain = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=redirects)
        traced = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=redirects)
        w.server._http_client = traced
        w._attach_wire_tracing()
        results[str(redirects)] = [await fetch_all(plain), await fetch_all(traced)]
        await plain.aclose(); await traced.aclose()
    print("RESULT " + json.dumps(results))

asyncio.run(main())
'''
        out = subprocess.run(
            [sys.executable, "-B", "-c", probe], capture_output=True, text=True, cwd=self.ROOT,
            env=worker_env(base_url="https://reg.example", mode="pr151"), timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        lines = out.stdout.splitlines()
        result = json.loads(next(line for line in lines if line.startswith("RESULT "))[7:])
        for redirects, (plain, traced) in result.items():
            with self.subTest(follow_redirects=redirects):
                self.assertEqual(plain, traced)
        wire = [json.loads(line) for line in lines if line.startswith('{"type": "http_wire"')]
        self.assertEqual(len(wire), 7)  # 3 + 4 responses (the redirect adds one when followed)
        self.assertTrue(all(isinstance(p["bytes"], int) for p in wire))

    def test_pinned_servers_never_stream_so_the_trace_hook_reads_nothing_early(self) -> None:
        """The response hook reads each body; that is only equivalent for non-streaming requests."""
        for mode in PROTOCOL_MODES:
            source = (self.ROOT / "vendor" / mode / "server.py").read_text(encoding="utf-8")
            with self.subTest(mode=mode):
                self.assertNotIn(".stream(", source)
                self.assertNotIn("stream=True", source)

    def test_worker_loads_the_pinned_server_unmodified_for_each_mode(self) -> None:
        """A real isolated worker per mode: its commit, its settings, its tools, and no cache left behind."""
        script = str(self.ROOT / "backend" / "mcp_worker.py")
        pins = load_pins()
        tool_names = {}
        for mode in PROTOCOL_MODES:
            with self.subTest(mode=mode):
                out = subprocess.run(
                    [sys.executable, "-I", "-B", script],
                    input='{"id": "1", "op": "list_tools"}\n{"id": "2", "op": "shutdown"}\n',
                    capture_output=True, text=True, cwd=self.ROOT,
                    env=worker_env(base_url="https://sdmx.example/rest", mode=mode), timeout=90,
                )
                self.assertEqual(out.returncode, 0, out.stderr[-800:])
                events = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
                ready = next(e for e in events if e.get("type") == "worker_ready")
                self.assertEqual(ready["protocolMode"], mode)
                self.assertEqual(ready["serverCommit"], pins[mode]["commit"])
                self.assertEqual(ready["serverRepo"], pins[mode]["repo"])
                self.assertEqual(ready["serverSettings"], {"SDMX_BASE_URL": "https://sdmx.example/rest"})
                listed = next(e for e in events if e.get("id") == "1")
                self.assertTrue(listed["ok"], listed)
                tool_names[mode] = {t["name"] for t in listed["result"]}
                verify_server_dir(mode)  # still exact: no __pycache__ written
        self.assertGreater(len(tool_names["legacy"]), 10)
        self.assertEqual(tool_names["legacy"], tool_names["pr151"])
        self.assertEqual(tool_names["pr151"], tool_names["arabic"])

    def test_each_mode_imports_its_own_folder_and_shows_its_own_behaviour(self) -> None:
        """All three commits really differ: legacy uses ?format=sdmx-json, pr151 drops it, arabic tokenizes Arabic."""
        probe = (
            "import json, sys, hashlib; import backend.mcp_worker as w; s = w.server;"
            "print(json.dumps({'file': s.__file__,"
            " 'sha': hashlib.sha256(open(s.__file__, 'rb').read()).hexdigest(),"
            " 'dataflowUrl': s._dataflow_url(),"
            " 'arabicTokens': s._query_tokens('الناتج المحلي')}))"
        )
        pins = load_pins()
        seen = {}
        for mode in PROTOCOL_MODES:
            out = subprocess.run(
                [sys.executable, "-B", "-c", probe], capture_output=True, text=True, cwd=self.ROOT,
                env=worker_env(base_url="https://sdmx.example/rest", mode=mode), timeout=60,
            )
            self.assertEqual(out.returncode, 0, out.stderr[-600:])
            seen[mode] = json.loads(out.stdout.strip().splitlines()[-1])
            self.assertEqual(Path(seen[mode]["file"]).resolve().parent, (self.ROOT / "vendor" / mode).resolve())
            self.assertEqual(seen[mode]["sha"], pins[mode]["files"]["server.py"])
        self.assertIn("format=sdmx-json", seen["legacy"]["dataflowUrl"])
        self.assertNotIn("format=sdmx-json", seen["pr151"]["dataflowUrl"])
        self.assertNotIn("format=sdmx-json", seen["arabic"]["dataflowUrl"])
        self.assertEqual(seen["pr151"]["arabicTokens"], [])
        self.assertIn("الناتج", seen["arabic"]["arabicTokens"])

    def test_worker_replaces_no_server_function(self) -> None:
        source = (self.ROOT / "backend" / "mcp_worker.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*server\.\w+\s*=", source, re.MULTILINE))
        self.assertNotIn("_apply_legacy_protocol_mode", source)
        self.assertNotIn("_apply_bilingual_arabic_mode", source)


class TestAppEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_healthz_and_config_never_leak_secrets(self) -> None:
        with patch.dict(
            os.environ,
            {"ANTHROPIC_API_KEY": "sk-ant-super-secret", "WORKBENCH_ACCESS_CODE": "secret-pass"},
            clear=False,
        ):
            h = self.client.get("/healthz")
            self.assertEqual(h.status_code, 200)
            body = h.json()
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["version"], APP_VERSION)
            self.assertNotIn("sk-ant-super-secret", h.text)
            self.assertNotIn("secret-pass", h.text)
            for mode, pin in load_pins().items():
                self.assertEqual(
                    body["servers"][mode],
                    {
                        "repo": pin["repo"],
                        "commit": pin["commit"],
                        "url": f"https://github.com/{pin['repo']}/commit/{pin['commit']}",
                        "verified": True,
                    },
                )

            cfg = self.client.get("/api/config")
            self.assertEqual(cfg.status_code, 200)
            raw = cfg.text
            self.assertNotIn("sk-ant-super-secret", raw)
            self.assertNotIn("secret-pass", raw)
            data = cfg.json()
            self.assertTrue(data["auth"]["serverKeyAvailable"])
            self.assertTrue(data["auth"]["serverKeyRequiresPasscode"])
            self.assertGreaterEqual(len(data["presets"]), 4)

    def test_uaestat_is_listed_but_disabled_and_refused(self) -> None:
        presets = {p["id"]: p for p in self.client.get("/api/config").json()["presets"]}
        self.assertFalse(presets["fcsc-uaestat"]["available"])
        self.assertIn("Coming soon", presets["fcsc-uaestat"]["unavailable_note"])
        self.assertTrue(all(p["available"] for pid, p in presets.items() if pid != "fcsc-uaestat"))
        r = self.client.post("/api/probe", json={"presetId": "fcsc-uaestat"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("not available yet", r.json()["detail"])

    def test_index_serves_html_with_security_headers(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("SDMX MCP Workbench", r.text)
        self.assertNotIn("observatory", r.text.lower())
        self.assertEqual(r.headers.get("x-frame-options"), "DENY")
        self.assertEqual(r.headers.get("x-content-type-options"), "nosniff")

    def test_chat_stream_requires_auth_when_unconfigured(self) -> None:
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "", "WORKBENCH_ACCESS_CODE": ""}, clear=False):
            r = self.client.post(
                "/api/chat/stream",
                json={"prompt": "test", "presetId": "abs-australia"},
            )
            self.assertEqual(r.status_code, 401)

    def test_unauthenticated_chat_never_reaches_the_target_lookup(self) -> None:
        """Auth is checked before the URL is validated, which does a DNS lookup."""
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "", "WORKBENCH_ACCESS_CODE": ""}, clear=False), \
                patch("backend.app._resolve_target_url") as resolve:
            r = self.client.post("/api/chat/stream", json={"prompt": "test", "presetId": "abs-australia"})
        self.assertEqual(r.status_code, 401)
        resolve.assert_not_called()

    def test_authenticated_chat_with_a_bad_target_is_a_400(self) -> None:
        r = self.client.post(
            "/api/chat/stream",
            headers={"X-Anthropic-Key": "sk-ant-api03-1234567890abcdef"},
            json={"prompt": "test", "presetId": "custom", "customBaseUrl": "https://127.0.0.1/rest"},
        )
        self.assertEqual(r.status_code, 400)


class TestMultiProviderLLM(unittest.IsolatedAsyncioTestCase):
    """Provider registry, SSRF guards for custom LLM base URLs, and OpenAI-compatible tool loop."""

    def test_llm_base_url_ssrf_guards(self) -> None:
        with patch.dict(os.environ, {"WORKBENCH_ALLOW_INSECURE_HTTP": ""}, clear=False):
            for bad in (
                "http://api.openai.com/v1",
                "http://127.0.0.1:11434/v1",
                "https://127.0.0.1/v1",
                "https://169.254.169.254/latest/meta-data",
                "https://10.0.0.2/v1",
                "https://localhost/v1",
                "https://user:pass@api.openai.com/v1",
                "https://api.openai.com/v1?x=1",
            ):
                with self.subTest(bad=bad):
                    with self.assertRaises(SecurityError):
                        validate_llm_base_url(bad, resolve_dns=False)
            self.assertEqual(
                validate_llm_base_url("https://api.openai.com/v1/", resolve_dns=False),
                "https://api.openai.com/v1",
            )

        with patch.dict(os.environ, {"WORKBENCH_ALLOW_INSECURE_HTTP": "true"}, clear=False):
            self.assertEqual(
                validate_llm_base_url("http://127.0.0.1:11434/v1/", resolve_dns=False),
                "http://127.0.0.1:11434/v1",
            )
            # Metadata / RFC1918 remain blocked even when local HTTP is allowed
            with self.assertRaises(SecurityError):
                validate_llm_base_url("http://169.254.169.254/latest/meta-data", resolve_dns=False)
            with self.assertRaises(SecurityError):
                validate_llm_base_url("http://10.0.0.5/v1", resolve_dns=False)

    def test_provider_key_resolution_and_pricing(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "", "WORKBENCH_ACCESS_CODE": ""}, clear=False):
            key, src = resolve_provider_api_key(
                provider_id="openai",
                provider_label="OpenAI",
                server_env_var="OPENAI_API_KEY",
                byok_key="sk-proj-1234567890",
                access_code=None,
            )
            self.assertEqual((key, src), ("sk-proj-1234567890", "byok"))
            with self.assertRaises(SecurityError):
                resolve_provider_api_key(
                    provider_id="openai",
                    provider_label="OpenAI",
                    server_env_var="OPENAI_API_KEY",
                    byok_key="short",
                    access_code=None,
                )
            key, src = resolve_provider_api_key(
                provider_id="openai-compatible",
                provider_label="Custom",
                server_env_var="OPENAI_COMPAT_API_KEY",
                byok_key=None,
                access_code=None,
                allow_keyless=True,
            )
            self.assertEqual((key, src), ("", "keyless"))

        self.assertGreater(estimate_cost_usd("gpt-4.1-mini", 10000, 1000, 5000, provider_id="openai"), 0)
        self.assertGreater(estimate_cost_usd("gemini-2.5-flash", 10000, 1000, provider_id="gemini"), 0)
        self.assertEqual(estimate_cost_usd("unknown-model", 10000, 1000), 0.0)

    def test_config_exposes_providers_and_chat_validates_provider_rules(self) -> None:
        client = TestClient(app)
        cfg = client.get("/api/config").json()
        provider_ids = [p["id"] for p in cfg["providers"]]
        for expected in ("anthropic", "openai", "gemini", "xai", "openrouter", "ai-gateway", "openai-compatible"):
            self.assertIn(expected, provider_ids)

        # Unknown provider -> 400
        r = client.post("/api/chat/stream", json={"prompt": "hi", "provider": "nonexistent"})
        self.assertEqual(r.status_code, 400)

        # OpenAI provider ignores X-Anthropic-Key -> 401
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=False):
            r = client.post(
                "/api/chat/stream",
                headers={"X-Anthropic-Key": "sk-ant-api03-1234567890abcdef"},
                json={"prompt": "hi", "provider": "openai", "model": "gpt-4.1-mini"},
            )
            self.assertEqual(r.status_code, 401)

        # Built-in provider refuses custom providerBaseUrl -> 400
        r = client.post(
            "/api/chat/stream",
            headers={"X-LLM-Key": "sk-proj-1234567890"},
            json={
                "prompt": "hi",
                "provider": "openai",
                "providerBaseUrl": "https://evil.example/v1",
                "model": "gpt-4.1-mini",
            },
        )
        self.assertEqual(r.status_code, 400)

        # Custom openai-compatible rejects SSRF base URL -> 400
        with patch.dict(os.environ, {"WORKBENCH_ALLOW_INSECURE_HTTP": ""}, clear=False):
            r = client.post(
                "/api/chat/stream",
                headers={"X-LLM-Key": "sk-custom-1234567890"},
                json={
                    "prompt": "hi",
                    "provider": "openai-compatible",
                    "providerBaseUrl": "https://169.254.169.254/v1",
                    "model": "llama3",
                },
            )
            self.assertEqual(r.status_code, 400)

    async def test_openai_compatible_provider_tool_call_and_error_handling(self) -> None:
        import httpx

        seen_payloads: list[dict] = []
        seen_auth: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_auth.append(request.headers.get("authorization", ""))
            body = json.loads(request.content.decode("utf-8"))
            seen_payloads.append(body)
            if len(seen_payloads) == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "finish_reason": "tool_calls",
                                "message": {
                                    "role": "assistant",
                                    "content": "Checking agencies.",
                                    "tool_calls": [
                                        {
                                            "id": "call_1",
                                            "type": "function",
                                            "function": {"name": "list_agencies", "arguments": "{}"},
                                        }
                                    ],
                                },
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 1000,
                            "completion_tokens": 40,
                            "prompt_tokens_details": {"cached_tokens": 400},
                        },
                    },
                )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": "UNICEF returned 1 agency."},
                        }
                    ],
                    "usage": {"prompt_tokens": 1200, "completion_tokens": 25},
                },
            )

        provider = OpenAICompatibleProvider(
            provider_id="openai",
            provider_label="OpenAI",
            model_id="gpt-4.1-mini",
            api_key="sk-proj-test-key",
            base_url="https://api.openai.com/v1",
            transport=httpx.MockTransport(handler),
        )
        try:
            tools, names = provider.prepare_tools(
                [{"name": "list_agencies", "description": "List agencies", "input_schema": {"type": "object"}}],
                tool_profile="lean",
            )
            self.assertEqual(names, ["list_agencies"])
            self.assertEqual(tools[0]["type"], "function")

            messages = provider.build_initial_messages(prompt="List agencies", history=[], resume_messages=None)
            self.assertEqual(messages[0]["role"], "system")

            turn1 = await provider.complete_turn(messages=messages, tools=tools)
            self.assertEqual(turn1.input_tokens, 600)
            self.assertEqual(turn1.cache_read_tokens, 400)
            self.assertEqual(turn1.output_tokens, 40)
            self.assertEqual(turn1.tool_calls, [{"id": "call_1", "name": "list_agencies", "input": {}}])

            messages.append(turn1.assistant_message)
            provider.append_tool_results(messages, [{"call_id": "call_1", "ok": True, "content": '["UNICEF"]'}])

            turn2 = await provider.complete_turn(messages=messages, tools=tools)
            self.assertEqual(turn2.tool_calls, [])
            self.assertEqual(turn2.text_parts, ["UNICEF returned 1 agency."])
            self.assertEqual(seen_auth, ["Bearer sk-proj-test-key", "Bearer sk-proj-test-key"])
            self.assertEqual(seen_payloads[1]["messages"][-1]["role"], "tool")
            self.assertEqual(seen_payloads[1]["messages"][-1]["tool_call_id"], "call_1")
        finally:
            await provider.aclose()

        # Verify 401 raises LLMProviderError cleanly
        bad_provider = OpenAICompatibleProvider(
            provider_id="openai",
            provider_label="OpenAI",
            model_id="o4-mini",
            api_key="sk-bad-key",
            base_url="https://api.openai.com/v1",
            retries=0,
            transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"error": {"message": "bad key"}})),
        )
        try:
            with self.assertRaises(LLMProviderError) as ctx:
                await bad_provider.complete_turn(messages=[{"role": "user", "content": "hi"}], tools=[])
            self.assertIn("401", str(ctx.exception))
        finally:
            await bad_provider.aclose()


if __name__ == "__main__":
    unittest.main()
