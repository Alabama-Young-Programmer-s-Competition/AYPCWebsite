"""Tests for the handoff. These tests do not start a browser."""
import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from .cheerpj import FERRY_FIXTURE, CheerpJDemo, require_loopback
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

    def test_only_http_loopback(self):
        require_loopback("http://127.0.0.1:8000")
        require_loopback("http://[::1]:8000")
        for url in ("https://api.example.org", "http://localhost.example.org", "http://u@localhost:8000"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                require_loopback(url)
