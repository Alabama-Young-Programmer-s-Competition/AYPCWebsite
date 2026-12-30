"""Adapter contract tests. Real Java execution requires --java PATH --check."""
import unittest
from pathlib import Path
from unittest.mock import Mock

from .java import JavaSandbox
from .sandbox import Result


class JavaTests(unittest.TestCase):
    def setUp(self):
        self.java = JavaSandbox.__new__(JavaSandbox)
        self.java.lib = Path("fixture-lib")
        self.java.compiler = Mock()
        self.java.runtime = Mock()

    def test_isolated_classpath(self):
        def compile_fixture(argv, stdin, seconds, memory, mounts, work):
            self.assertIn("-proc:none", argv)
            self.assertEqual(stdin, "")
            self.assertEqual((work / "Main.java").read_text(), "class Main {}")
            (work / "classes/Main.class").write_bytes(bytes.fromhex("cafebabe 0000 003d"))
            return Result("ok")

        self.java.compiler.run.side_effect = compile_fixture
        self.java.runtime.run.return_value = Result("ok", "42\n")
        result = self.java.run("class Main {}", "31 11", 2, 128)
        self.assertEqual(result.stdout, "42\n")
        argv, stdin, seconds, memory, mounts = self.java.runtime.run.call_args.args
        self.assertEqual(argv, ["java", "-cp", "/classes", "Main"])
        self.assertEqual((stdin, seconds, memory), ("31 11", 2, 128))
        self.assertEqual([(path, writable) for _, path, writable in mounts],
                         [("/lib", False), ("/classes", False)])
        self.assertFalse(mounts[1][0].exists())

    def test_compilation_failure(self):
        self.java.compiler.run.return_value = Result("runtime error", stderr="syntax error")
        self.assertEqual(self.java.run("class Main {", "", 1, 128).status, "compilation error")
        self.java.runtime.run.assert_not_called()

    def test_invalid_bytecode(self):
        def invalid(*args):
            (args[-1] / "classes/Main.class").write_bytes(b"invalid")
            return Result("ok")

        self.java.compiler.run.side_effect = invalid
        self.assertEqual(self.java.run("class Main {}", "", 1, 128).status, "internal error")
        self.java.runtime.run.assert_not_called()

    def test_invalid_limits(self):
        self.assertEqual(self.java.run("", "", 100, 128).status, "internal error")
        self.java.compiler.run.assert_not_called()
