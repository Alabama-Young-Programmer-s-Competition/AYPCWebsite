import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from .worker import WorkerAPI


class SiteTests(unittest.TestCase):
    def setUp(self):
        self.api = WorkerAPI("https://example.test", "x" * 32, languages=("python", "c", "cpp"))

    def test_read_only_probe(self):
        reply = {"ready": True, "languages": ["c", "cpp", "python"], "demo": False}
        with patch.object(self.api, "post", return_value=reply) as post:
            self.api.preflight()
            post.assert_called_once_with("/preflight", {"languages": ["python", "c", "cpp"]})

    def test_rejects_demo_and_missing_languages(self):
        for reply in (None, {"ready": True, "languages": ["c", "cpp", "python"], "demo": True},
                      {"ready": True, "languages": ["python"], "demo": False}):
            with patch.object(self.api, "post", return_value=reply), self.assertRaises(RuntimeError):
                self.api.preflight()

    def test_auth_error_does_not_include_provider_details(self):
        error = HTTPError(self.api.base, 403, "private detail", {}, None)
        self.addCleanup(error.close)
        with patch.object(self.api, "post", side_effect=error), self.assertRaises(RuntimeError) as raised:
            self.api.preflight()
        self.assertNotIn("private", str(raised.exception))
        self.assertIn("403", str(raised.exception))

    def test_reviewed_worker_requires_job_approval(self):
        from unittest.mock import Mock
        from .worker import work_once
        from .sandbox import Result

        runner = Mock()
        runner.run_reviewed.return_value = Result("ok", "29")
        api = WorkerAPI("https://example.test", "x" * 32, languages=("java",), reviewed_java=True)
        job = dict(id="id", lease="lease", language="java", source="class Main {}", stdin="15 1", seconds=2, memory=128)
        with patch.object(api, "post", side_effect=[job, {}, dict(job, reviewed_java=True), {}]):
            with patch("builtins.print"):
                work_once(api, {"java": runner})
            runner.run_reviewed.assert_not_called()
            work_once(api, {"java": runner})
            runner.run_reviewed.assert_called_once_with("class Main {}", "15 1", 2, 128)
            runner.run.assert_not_called()
