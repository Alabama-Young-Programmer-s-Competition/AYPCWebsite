"""Reject unexpected queue contents before any real language worker sees the job."""
import unittest
from unittest.mock import patch

from .rehearsal_cases import RehearsalAPI, SOLUTIONS, WRONG
from .worker import WorkerAPI


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.api = RehearsalAPI("http://127.0.0.1:8080", "x" * 32, tuple(SOLUTIONS))

    def test_no_remote_rehearsal(self):
        with self.assertRaises(ValueError):
            RehearsalAPI("https://example.org", "x" * 32, tuple(SOLUTIONS))

    def test_exact_fixture_pairs(self):
        for language, (_, source) in SOLUTIONS.items():
            self.api.expected = (language, source)
            for stdin in ("15 1", "1 5"):
                job = {"language": language, "source": source, "stdin": stdin}
                with patch.object(WorkerAPI, "post", return_value=job):
                    self.assertEqual(self.api.post("/claim", {}), job)

    def test_wrong_answer_is_python_only(self):
        for lang in ("python", "java"):
            self.api.expected = (lang, WRONG)
            job = {"language": lang, "source": WRONG, "stdin": "15 1"}
            with patch.object(WorkerAPI, "post", return_value=job):
                if lang == "python":
                    self.assertEqual(self.api.post("/claim", {}), job)
                else:
                    with self.assertRaises(RuntimeError):
                        self.api.post("/claim", {})

    def test_foreign_source_input_or_unexpected_job(self):
        source = SOLUTIONS["c"][1]
        job = {"language": "c", "source": source, "stdin": "15 1"}
        for reply, expected in ((job, None), (job, ("cpp", source)),
                                (dict(job, stdin="unknown"), ("c", source)),
                                (dict(job, source="different"), ("c", "different"))):
            self.api.expected = expected
            with patch.object(WorkerAPI, "post", return_value=reply), self.assertRaises(RuntimeError):
                self.api.post("/claim", {})
