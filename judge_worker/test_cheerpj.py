"""Tests for the handoff. These tests do not start a browser."""
import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from .cheerpj import CDN_LOADER_ERROR, FERRY_FIXTURE, FIXTURE, INVALID, CheerpJDemo, require_loopback
from .cheerpj_driver import CDN_LOADER, ORIGIN, serve_asset
from .sandbox import Result
from .worker import work_once


class CheerpJTests(unittest.TestCase):
    def setUp(self):
        self.runner = CheerpJDemo.__new__(CheerpJDemo)
        self.runner.assets = Path("/fixture/runtime")
        self.runner.chromium = Path("/fixture/chromium")

    def test_java_worker_sends_only_execution_fields(self):
        api = Mock(languages=("java",))
        api.post.side_effect = [
            {"id": "job", "lease": "lease", "language": "java", "source": FERRY_FIXTURE,
             "stdin": "15 1", "seconds": 2, "memory": 128},
            {"recorded": True},
        ]

        def launch(args, **options):
            request, reply = map(Path, args[-2:])
            self.assertEqual(json.loads(request.read_text()), {
                "source": FERRY_FIXTURE.rstrip(), "stdin": "15 1", "seconds": 2, "memory": 128,
            })
            self.assertEqual(set(options["env"]), {"HOME", "TMPDIR", "PATH"})
            self.assertTrue(options["start_new_session"])
            reply.write_text(json.dumps({"status": "ok", "stdout": "29\n"}))
            child = Mock()
            child.wait.return_value = 0
            return nullcontext(child)

        with patch("judge_worker.cheerpj.subprocess.Popen", side_effect=launch):
            self.assertTrue(work_once(api, {"java": self.runner}))
        self.assertEqual(api.post.call_args_list[0].args, ("/claim", {"languages": ["java"]}))
        path, result = api.post.call_args.args
        self.assertEqual(path, "/result")
        self.assertEqual((result["job_id"], result["lease"], result["status"], result["stdout"]),
                         ("job", "lease", "ok", "29\n"))

    def test_unknown_source_never_launches_browser(self):
        with patch("judge_worker.cheerpj.subprocess.Popen") as launch:
            result = self.runner.run("class Main {}", "", 2, 128)
        launch.assert_not_called()
        self.assertEqual(result.status, "compilation error")

    def test_cdn_rejects_unknown_input_before_starting_browser(self):
        self.runner.assets = None
        with patch("judge_worker.cheerpj.subprocess.Popen") as launch:
            result = self.runner.run(FIXTURE, "13 17", 2, 128)
        launch.assert_not_called()
        self.assertEqual(result.status, "runtime error")

    def test_cdn_startup_requires_output_syntax_error_and_outage(self):
        self.runner.assets = None
        replies = [Result("ok", "42\n"), Result("compilation error"),
                   Result("internal error", stderr=CDN_LOADER_ERROR)]
        with patch.object(self.runner, "_run", side_effect=replies) as run:
            self.runner.check()
        self.assertEqual(run.call_args_list[0].args[:2], (FIXTURE, "31 11\n"))
        self.assertEqual(run.call_args_list[1].args[0], INVALID)
        self.assertEqual(run.call_args_list[2].kwargs, {"block_cdn": True})
        replies[-1] = Result("ok", "42\n")
        with patch.object(self.runner, "_run", side_effect=replies), self.assertRaises(RuntimeError):
            self.runner.check()

    def test_only_http_loopback(self):
        require_loopback("http://127.0.0.1:8000")
        require_loopback("http://[::1]:8000")
        for url in ("https://api.example.org", "http://localhost.example.org", "http://u@localhost:8000"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_loopback(url)


class BrowserRouteTests(unittest.IsolatedAsyncioTestCase):
    def route(self, url, method="GET"):
        route = Mock(request=Mock(url=url, method=method, headers={}))
        route.fulfill = AsyncMock()
        route.abort = AsyncMock()
        route.fetch = AsyncMock()
        return route

    async def test_runner_pages_use_correct_loader_and_local_logos(self):
        for assets, expected in ((None, CDN_LOADER), (Path("/runtime"), "/runtime/loader.js")):
            route = self.route(ORIGIN + "/")
            await serve_asset(route, assets)
            page = route.fulfill.call_args.kwargs
            self.assertIn(f'<script src="{expected}">', page["body"])
            self.assertIn('alt="CheerpJ"', page["body"])
            for variant in ("light", "dark"):
                path = f"/cheerpj-logo-{variant}.png"
                self.assertIn(path, page["body"])
                logo = self.route(ORIGIN + path)
                await serve_asset(logo, assets)
                self.assertEqual(logo.fulfill.call_args.kwargs["path"].read_bytes()[:8],
                                 b"\x89PNG\r\n\x1a\n")

    async def test_cdn_local_mode_and_other_origins_are_blocked(self):
        for url, method, assets in ((CDN_LOADER, "GET", Path("/runtime")),
                                    ("https://example.org/", "GET", None),
                                    (CDN_LOADER, "POST", None)):
            route = self.route(url, method)
            await serve_asset(route, assets)
            route.abort.assert_awaited_once()
            route.fetch.assert_not_awaited()

    async def test_missing_cdn_asset_and_no_redirect_following(self):
        route = self.route(CDN_LOADER)
        await serve_asset(route, None, block_cdn=True)
        self.assertEqual(route.fulfill.call_args.kwargs["status"], 503)
        route.fetch.assert_not_awaited()

        for code in (404, 302):
            route = self.route(CDN_LOADER)
            response = Mock(status=code, dispose=AsyncMock())
            route.fetch.return_value = response
            await serve_asset(route, None)
            route.fetch.assert_awaited_once_with(max_redirects=0, timeout=15000)
            response.dispose.assert_awaited_once()
            if code == 404:
                route.fulfill.assert_awaited_once_with(response=response)
            else:
                route.abort.assert_awaited_once()
