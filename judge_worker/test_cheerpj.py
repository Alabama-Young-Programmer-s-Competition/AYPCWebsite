"""Tests for the handoff. These tests do not start a browser."""
import asyncio
import base64
import json
import errno
import unittest
from contextlib import nullcontext
from pathlib import Path
from subprocess import TimeoutExpired
from unittest.mock import AsyncMock, Mock, patch

from .cheerpj import CDN_LOADER_ERROR, FERRY_FIXTURE, FIXTURE, INVALID, CheerpJDemo, cleanup_scratch, require_loopback
from .cheerpj import OUTPUT_PROBE, TIME_PROBE
from .cheerpj_driver import CDN_LOADER, ORIGIN, export_fixture, run_case, run_fixture, serve_asset
from .cheerpj_driver import MemoryMonitorError, RendererLimitExceeded, guarded_evaluation, renderer_rss_kib
from .sandbox import Result
from .worker import work_once


class CheerpJTests(unittest.TestCase):
    def setUp(self):
        self.runner = CheerpJDemo.__new__(CheerpJDemo)
        self.runner.split = False
        self.runner.memory_guard = False
        self.runner.offline_execution = False
        self.runner.assets = Path("/fixture/runtime")
        self.runner.chromium = Path("/fixture/chromium")

    def test_profile_cleanup_retries_directory_race(self):
        scratch = Mock()
        scratch.cleanup.side_effect = [OSError(errno.ENOTEMPTY, "profile in use"), None]
        with patch("judge_worker.cheerpj.sleep"):
            cleanup_scratch(scratch)
        self.assertEqual(scratch.cleanup.call_count, 2)

    def test_timeout_reports_phase_from_driver(self):
        def launch(args, **options):
            (options["cwd"] / "phase").write_text("javac harness compilation")
            (options["cwd"] / "diagnostic").write_text("CDN HTTP 502 for /runtime/file.jar")
            child = Mock()
            child.wait.side_effect = TimeoutExpired(args, 45)
            child.poll.return_value = 0
            return nullcontext(child)

        with patch("judge_worker.cheerpj.subprocess.Popen", side_effect=launch):
            result = self.runner.run(FIXTURE, "31 11", 3, 128)
        self.assertEqual(result.status, "internal error")
        self.assertEqual(result.stderr, "CheerpJ timed out after 45s during javac harness compilation. "
                         "Last browser diagnostic: CDN HTTP 502 for /runtime/file.jar")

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

    def test_fixture_boundary_in_both_modes(self):
        for assets in (None, Path("/fixture/runtime")):
            self.runner.assets = assets
            with patch.object(self.runner, "_launch") as launch:
                for source, stdin in ((FIXTURE, "13 17"), (FERRY_FIXTURE, "31 11"),
                                      (OUTPUT_PROBE, ""), (TIME_PROBE, ""), (INVALID, "private")):
                    self.assertNotEqual(self.runner.run(source, stdin, 2, 128).status, "ok")
                launch.assert_not_called()

    def test_rehearsal_requires_both_limits(self):
        good = [Result("output limit"), Result("ok", "awake\n"), Result("timeout")]
        with patch.object(self.runner, "_launch", side_effect=good) as launch:
            self.runner.check_limits()
        short, long = launch.call_args_list[1:]
        self.assertEqual(short.args[:3], (TIME_PROBE, "S", 1))
        self.assertEqual(long.args[:3], (TIME_PROBE, "L", 1))
        for replies in ([Result("ok")], good[:1] + [Result("timeout")],
                        good[:1] + [Result("ok", "")], good[:2] + [Result("internal error")]):
            with patch.object(self.runner, "_launch", side_effect=replies), self.assertRaises(RuntimeError):
                self.runner.check_limits()

    def test_cdn_startup_requires_output_syntax_error_and_outage(self):
        self.runner.assets = None
        replies = [Result("ok", "42\n"), Result("compilation error"),
                   Result("internal error", stderr=CDN_LOADER_ERROR)]
        with patch.object(self.runner, "_run", side_effect=replies) as run:
            self.runner.check()
        self.assertEqual(run.call_args_list[0].args[:2], (FIXTURE, "31 11\n"))
        self.assertEqual(run.call_args_list[1].args[0], INVALID)
        self.assertEqual(run.call_args_list[2].kwargs, {"block_cdn": True})
        with patch.object(self.runner, "_run", side_effect=replies) as run:
            self.runner.check(standalone=True)
        self.assertEqual([call.kwargs.get("deadline") for call in run.call_args_list], [150, 150, None])
        replies[-1] = Result("ok", "42\n")
        with patch.object(self.runner, "_run", side_effect=replies), self.assertRaises(RuntimeError):
            self.runner.check()

    def test_only_http_loopback(self):
        require_loopback("http://127.0.0.1:8000")
        require_loopback("http://[::1]:8000")
        for url in ("https://api.example.org", "http://localhost.example.org", "http://u@localhost:8000"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_loopback(url)


class SplitBrowserTests(unittest.IsolatedAsyncioTestCase):
    params = dict(source=FIXTURE, stdin="31 11", split=True, memory_guard=True, seconds=3, memory=128)

    async def test_separate_browser_payloads(self):
        compiled = {"status": "compiled", "classes": "fixture"}
        with patch("judge_worker.cheerpj_driver.execute", side_effect=[compiled, {"status": "ok"}]) as launch:
            reply = await run_case(None, None, self.params, offline_execution=True)
        self.assertEqual(reply["status"], "ok")
        compiler, execution = launch.await_args_list
        self.assertEqual(compiler.args[2], dict(source=FIXTURE, compile_only=True))
        self.assertEqual(execution.args[2], dict(classes="fixture", stdin="31 11", memory_guard=True,
                                                 seconds=3, memory=128))

    async def test_no_execution_after_compile_error_or_without_offline_mode(self):
        with patch("judge_worker.cheerpj_driver.execute", return_value={"status": "compilation error"}) as launch:
            self.assertEqual((await run_case(None, None, self.params))["status"], "internal error")
            launch.assert_not_awaited()
            result = await run_case(None, None, self.params, offline_execution=True)
            self.assertEqual(result["status"], "compilation error")
            launch.assert_awaited_once()

    async def test_fixed_class_names_and_version(self):
        valid = base64.b64encode(bytes.fromhex("cafebabe 0000 003d") + b"fixture").decode()
        page = Mock(evaluate=AsyncMock(side_effect=["compiled", "Main.class\nMain$Pair.class", valid, valid]))
        result = await export_fixture(page, Mock())
        self.assertEqual(result["classes"], "Main.class:" + valid + "\nMain$Pair.class:" + valid)
        for invalid in (None, "bad!", "Y2xhc3M=", "x" * 44000):
            page.evaluate = AsyncMock(side_effect=["compiled", "Main.class", invalid])
            self.assertEqual((await export_fixture(page, Mock()))["status"], "internal error")

    async def test_network_guard_precedes_bytecode_and_stdin(self):
        page = Mock()
        page.context.route = AsyncMock()
        async def evaluate(script, *args):
            if args:
                page.context.route.assert_awaited_once()
            return {"status": "ok"} if "cjFileBlob" in script else 0
        page.evaluate = AsyncMock(side_effect=evaluate)
        result = await run_fixture(page, "31 11", 3, Mock(), offline_execution=True, classes="fixture")
        self.assertEqual(result["status"], "ok")
        self.assertEqual([c.args[1] for c in page.evaluate.await_args_list if len(c.args) == 2],
                         ["fixture", "31 11"])


class MemoryGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_renderer_rss_is_counted(self):
        session = AsyncMock()
        session.send.return_value = {"processInfo": [
            {"id": 33, "type": "browser"}, {"id": 44, "type": "renderer"},
            {"id": 55, "type": "Renderer"}]}
        proc = Mock(returncode=0)
        proc.communicate = AsyncMock(return_value=(b" 44 1000\n 55 2000\n", None))
        with patch("asyncio.create_subprocess_exec", return_value=proc) as ps:
            self.assertEqual(await renderer_rss_kib(session), 3000)
            self.assertEqual(ps.await_args.args, ("/bin/ps", "-p", "44,55", "-o", "pid=,rss="))
            proc.communicate.return_value = (b"44 1000", None)
            with self.assertRaises(MemoryMonitorError):
                await renderer_rss_kib(session)

    async def test_final_sample_and_baseline(self):
        page = AsyncMock()
        page.evaluate.return_value = 42
        for growth in (8192, 8193):
            with patch("judge_worker.cheerpj_driver.renderer_rss_kib",
                       side_effect=[500000, 500000 + growth]):
                if growth == 8192:
                    self.assertEqual(await guarded_evaluation(page, "control", 8), 42)
                else:
                    with self.assertRaises(RendererLimitExceeded):
                        await guarded_evaluation(page, "control", 8)

    async def test_running_evaluation_cancelled_on_growth(self):
        page = AsyncMock()
        cancelled = asyncio.Event()

        async def pending(script):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        page.evaluate.side_effect = pending
        with patch("judge_worker.cheerpj_driver.renderer_rss_kib", side_effect=[500000, 520000]):
            with self.assertRaises(RendererLimitExceeded):
                await asyncio.wait_for(guarded_evaluation(page, "control", 8), 2)
        self.assertTrue(cancelled.is_set())

    async def test_guard_failure_cannot_be_accepted(self):
        for error, expected in ((RendererLimitExceeded(), "memory limit"),
                                (MemoryMonitorError("unavailable"), "internal error")):
            page = Mock(evaluate=AsyncMock(side_effect=["compiled", None]))
            with patch("judge_worker.cheerpj_driver.guarded_evaluation", side_effect=error):
                result = await run_fixture(page, "31 11", 2, Mock(), memory_mib=128)
            self.assertEqual(result["status"], expected)
            self.assertNotIn("stdout", result)


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdin_only_after_successful_compilation(self):
        page = Mock(evaluate=AsyncMock(side_effect=["compiled", None, 0, {"status": "ok"}]))
        result = await run_fixture(page, "31 11", 2, Mock())
        self.assertEqual(result["status"], "ok")
        calls = page.evaluate.await_args_list
        self.assertEqual(len(calls[0].args), 1)
        self.assertEqual(calls[1].args[1], "31 11")
        self.assertIn('"run"', calls[2].args[0])

    async def test_offline_rehearsal_blocks_requests_before_input(self):
        page = Mock()
        page.context.route = AsyncMock()

        async def evaluate(script, *args):
            if '"compile"' in script:
                page.context.route.assert_not_awaited()
                return "compiled"
            page.context.route.assert_awaited_once()
            if args:
                pattern, handler = page.context.route.await_args.args
                self.assertEqual(pattern, "**/*")
                request = AsyncMock()
                request.request.headers = {}
                request.request.url = CDN_LOADER
                await handler(request)
                request.abort.assert_awaited_once()
            return 0 if '"run"' in script else {"status": "ok"}

        page.evaluate = evaluate
        result = await run_fixture(page, "31 11", 2, Mock(), offline_execution=True)
        self.assertEqual(result["status"], "ok")

    async def test_blocked_download_is_not_a_successful_timeout_probe(self):
        page = Mock()
        page.context.route = AsyncMock()

        async def evaluate(script, *args):
            if '"compile"' in script:
                return "compiled"
            if '"run"' in script:
                handler = page.context.route.await_args.args[1]
                route = AsyncMock()
                route.request.headers = {"range": "bytes=0-9"}
                route.request.url = CDN_LOADER + "?private"
                await handler(route)
                await asyncio.Event().wait()

        page.evaluate = evaluate
        result = await run_fixture(page, "", 0.02, Mock(), offline_execution=True)
        self.assertEqual(result["status"], "internal error")
        self.assertIn("including 1 to the CDN", result["stderr"])
        self.assertIn(".js, byte-range", result["stderr"])
        self.assertNotIn("private", result["stderr"])

    async def test_offline_sleep_requires_matching_successful_control(self):
        for output, second_range, expected in (
            ("awake\n", "bytes=0-9", "timeout"),
            ("awake\n", "bytes=10-19", "internal error"),
            ("", "bytes=0-9", "internal error"),
        ):
            page = Mock()
            page.context.route = AsyncMock()
            runs = 0

            async def evaluate(script, *args):
                nonlocal runs
                if '"compile"' in script:
                    return "compiled"
                if '"run"' in script:
                    runs += 1
                    route = AsyncMock()
                    route.request.url = CDN_LOADER
                    route.request.headers = {"range": "bytes=0-9" if runs == 1 else second_range}
                    await page.context.route.await_args.args[1](route)
                    route.abort.assert_awaited_once()
                    if runs == 2:
                        await asyncio.Event().wait()
                    return 0
                return {"status": "ok", "stdout": output}

            page.evaluate = evaluate
            with patch("judge_worker.cheerpj_driver.monotonic", side_effect=[0, 4]):
                result = await run_fixture(page, "L", 0.03, Mock(), offline_execution=True, sleep_control=True)
            self.assertEqual(result["status"], expected)
            self.assertEqual(runs, 2 if output else 1)

    async def test_compilation_failure_skips_input_and_execution(self):
        page = Mock(evaluate=AsyncMock(side_effect=["compilation error", {"status": "compilation error"}]))
        result = await run_fixture(page, "31 11", 2, Mock())
        self.assertEqual(result["status"], "compilation error")
        self.assertEqual(page.evaluate.await_count, 2)
        for call in page.evaluate.await_args_list:
            self.assertEqual(len(call.args), 1)
            self.assertNotIn('"run"', call.args[0])

    async def test_timeout_does_not_read_partial_output(self):
        async def evaluate(script, *args):
            if '"compile"' in script:
                return "compiled"
            if '"run"' in script:
                await asyncio.Event().wait()

        page = Mock(evaluate=AsyncMock(side_effect=evaluate))
        result = await run_fixture(page, "", 0.01, Mock())
        self.assertEqual(result["status"], "timeout")
        self.assertIn("0.01s after compilation", result["stderr"])
        self.assertEqual(page.evaluate.await_count, 3)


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
            policy = page["headers"]["Content-Security-Policy"].split("; ")
            frames = [item for item in policy if item.startswith("frame-src ")]
            self.assertEqual(frames, ["frame-src https://cjrtnc.leaningtech.com"
                                      if assets is None else "frame-src 'none'"])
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
                                    ("https://cjrtnc.leaningtech.com.example.org/", "GET", None),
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

    async def test_cdn_range_requests_disable_compression(self):
        route = self.route(CDN_LOADER)
        route.request.headers = {"range": "bytes=128-255"}
        response = Mock(status=206, dispose=AsyncMock())
        route.fetch.return_value = response
        await serve_asset(route, None)
        route.fetch.assert_awaited_once_with(max_redirects=0, timeout=15000,
                                             headers={"range": "bytes=128-255", "accept-encoding": "identity"})
        route.fulfill.assert_awaited_once_with(response=response)
