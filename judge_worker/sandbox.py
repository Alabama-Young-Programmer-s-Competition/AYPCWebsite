"""Run each test in a fresh WASI store with no network or host credentials."""
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Timer
from time import monotonic

import wasmtime

STDOUT_LIMIT = 65_536
STDERR_LIMIT = 8_192


@dataclass
class Result:
    status: str
    stdout: str = ""
    stderr: str = ""
    elapsed: float = 0


class Capture:
    def __init__(self, limit):
        self.limit = limit
        self.data = bytearray()
        self.overflow = False

    def write(self, chunk):
        if len(self.data) + len(chunk) > self.limit:
            self.overflow = True
            return -1
        self.data.extend(chunk)
        return len(chunk)

    def text(self):
        return self.data.decode("utf-8", errors="replace")


def exit_status(code, stderr):
    if code == 0:
        return "ok"
    last_line = stderr.rstrip().rsplit("\n", 1)[-1].split(":", 1)[0]
    if last_line == "MemoryError":
        return "memory limit"
    if last_line in ("SyntaxError", "IndentationError", "TabError"):
        return "compilation error"
    return "runtime error"


class PythonSandbox:
    def __init__(self, module: Path, stdlib: Path):
        if not module.is_file() or not stdlib.is_dir():
            raise ValueError("Point the worker to the extracted CPython WASI module and lib directory.")
        self.stdlib = stdlib.resolve()
        config = wasmtime.Config()
        config.epoch_interruption = True
        self.engine = wasmtime.Engine(config)
        self.module = wasmtime.Module.from_file(self.engine, str(module))
        self.linker = wasmtime.Linker(self.engine)
        self.linker.define_wasi()

    def run(self, source: str, stdin: str, seconds: float, memory: int) -> Result:
        if not 0.1 <= seconds <= 10 or not 16 <= memory <= 512:
            return Result("internal error")
        stdout = Capture(STDOUT_LIMIT)
        stderr = Capture(STDERR_LIMIT)
        wasi = wasmtime.WasiConfig()
        wasi.argv = ["/runtime/bin/python3", "-s", "-S", "-B", "-c", source]
        wasi.env = [("PYTHONHOME", "/runtime"), ("PYTHONIOENCODING", "utf-8")]
        wasi.preopen_dir(str(self.stdlib), "/runtime/lib", fs_mutable=False)
        wasi.stdout_custom = stdout.write
        wasi.stderr_custom = stderr.write
        store = wasmtime.Store(self.engine)
        store.set_limits(memory_size=memory * 1024 * 1024)
        store.set_epoch_deadline(1)
        with NamedTemporaryFile() as input_file:
            input_file.write(stdin.encode("utf-8"))
            input_file.flush()
            wasi.stdin_file = input_file.name
            store.set_wasi(wasi)
            start = monotonic()
            timer = Timer(seconds, self.engine.increment_epoch)
            timer.start()
            try:
                instance = self.linker.instantiate(store, self.module)
                instance.exports(store)["_start"](store)
                status = "ok"
            except wasmtime.ExitTrap as error:
                status = exit_status(error.code, stderr.text())
            except wasmtime.Trap as error:
                status = "timeout" if error.trap_code == wasmtime.TrapCode.INTERRUPT else "runtime error"
            except wasmtime.WasmtimeError:
                status = "internal error"
            finally:
                timer.cancel()
                timer.join()
        if stdout.overflow or stderr.overflow:
            status = "output limit"
        message = "Standard output or standard error exceeded the limit." if status == "output limit" else stderr.text()
        return Result(status, stdout.text(), message, min(monotonic() - start, 30))

    def check(self):
        checks = [
            ("import math; print(math.isqrt(int(input())))", "81\n", 3, "ok", "9\n"),
            ("raise ValueError('fixture')", "", 2, "runtime error", ""),
            ("if:", "", 2, "compilation error", ""),
            ("while True: pass", "", 0.5, "timeout", ""),
            ("bytearray(256 * 1024 * 1024)", "", 3, "memory limit", ""),
            ("print('x' * 100_000)", "", 3, "output limit", None),
        ]
        for source, stdin, seconds, status, stdout in checks:
            result = self.run(source, stdin, seconds, 128)
            if result.status != status or (stdout is not None and result.stdout != stdout):
                raise RuntimeError(f"Sandbox check expected {status}, got {result.status}. Verify the WASI module and lib directory.")
        with NamedTemporaryFile() as host_file:
            source = f"import os; print(os.path.isfile({host_file.name!r})); print('WORKER_SECRET' in os.environ)"
            result = self.run(source, "", 3, 128)
        if result.status != "ok" or result.stdout != "False\nFalse\n":
            raise RuntimeError("The sandbox failed the host file and environment isolation check.")
