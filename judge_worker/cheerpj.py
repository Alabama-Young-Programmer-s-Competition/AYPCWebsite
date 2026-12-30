"""Loopback-only Java experiment. The runner receives no API credentials."""
import json
import os
import signal
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urlsplit

from .sandbox import Result, STDERR_LIMIT, STDOUT_LIMIT

ROOT = Path(__file__).parent.resolve()
FIXTURE = """import java.util.Scanner;
public class Main {
    record Pair(int a, int b) {}
    public static void main(String[] args) {
        var in = new Scanner(System.in);
        var pair = new Pair(in.nextInt(), in.nextInt());
        System.out.println(pair.a() + pair.b());
    }
}
"""
FERRY_FIXTURE = """import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        var in = new Scanner(System.in);
        int passengers = in.nextInt();
        int spareTickets = in.nextInt();
        System.out.println(Math.max(0, passengers * 2 - spareTickets));
    }
}
"""
INVALID = "public class Main {"
STATUSES = {"ok", "compilation error", "runtime error", "internal error", "output limit"}
REPLY_LIMIT = 512 * 1024
CDN_LOADER_ERROR = "CheerpJ CDN loader unavailable."
CDN_FIXTURES = {
    (FIXTURE.rstrip(), "31 11"),
    (FIXTURE.rstrip(), "-5 8"),
    (FERRY_FIXTURE.rstrip(), "15 1"),
    (FERRY_FIXTURE.rstrip(), "1 5"),
    (INVALID, ""),
}


def cleanup_scratch(scratch):
    # Chromium can finish writing its profile just after the driver exits.
    for delay in (0, 0.1, 0.25, 0.5):
        sleep(delay)
        try:
            scratch.cleanup()
        except OSError:
            continue
        return
    print("CheerpJ could not fully remove its temporary browser profile.", file=sys.stderr)


def require_loopback(origin):
    url = urlsplit(origin)
    if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None or url.password is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("The CheerpJ demo needs an HTTP loopback BACKEND_URL.")


def read_result(path, elapsed):
    with path.open("rb") as stream:
        raw = stream.read(REPLY_LIMIT + 1)
    if len(raw) > REPLY_LIMIT:
        return Result("internal error")
    fields = json.loads(raw)
    if not isinstance(fields, dict):
        return Result("internal error")
    status = fields.get("status")
    stdout, stderr = fields.get("stdout", ""), fields.get("stderr", "")
    if (not isinstance(status, str) or status not in STATUSES
            or not isinstance(stdout, str) or not isinstance(stderr, str)):
        return Result("internal error")
    if len(stdout.encode()) > STDOUT_LIMIT or len(stderr.encode()) > STDERR_LIMIT:
        return Result("output limit")
    return Result(status, stdout, stderr, min(elapsed, 30))


class CheerpJDemo:
    def __init__(self, assets, chromium):
        self.assets = assets.resolve() if assets is not None else None
        self.chromium = chromium.resolve()
        if self.assets is not None and not (self.assets / "loader.js").is_file():
            raise ValueError("Provide an authorized CheerpJ distribution containing loader.js.")
        if not self.chromium.is_file():
            raise ValueError("Provide a local Chromium executable.")
        if find_spec("playwright") is None:
            raise ValueError("Install Playwright in the judge worker's virtual environment for this demo.")

    def run(self, source, stdin, seconds, memory):
        return self._run(source, stdin, seconds, memory)

    def _run(self, source, stdin, seconds, memory, *, block_cdn=False, deadline=45):
        # The demo has no OS memory cap. Limit it to the reviewed fixtures.
        source = source.rstrip()
        if source not in (FIXTURE.rstrip(), FERRY_FIXTURE.rstrip(), INVALID):
            return Result("compilation error", stderr="CheerpJ demo accepts only the built-in Java fixtures.")
        if not 0.1 <= seconds <= 10 or not 16 <= memory <= 512 or len(stdin.encode()) > 65536:
            return Result("internal error")
        values = stdin.split()
        if self.assets is None and (source, " ".join(values)) not in CDN_FIXTURES:
            return Result("runtime error", stderr="CheerpJ CDN demo accepts only built-in synthetic inputs.")
        if self.assets is None:
            # Send canonical synthetic text only, even if the caller adds whitespace.
            stdin = " ".join(values) + "\n" if values else ""
        if source != INVALID and (len(values) != 2 or any(len(v) > 10 for v in values)):
            return Result("runtime error", stderr="The demo fixture expects two small integers.")
        started = monotonic()
        temporary = TemporaryDirectory(prefix="aypc-cheerpj-")
        try:
            directory = temporary.name
            scratch = Path(directory)
            request = scratch / "request.json"
            result = scratch / "result.json"
            request.write_text(json.dumps({"source": source, "stdin": stdin, "seconds": seconds, "memory": memory}))
            args = [sys.executable, "-I", str(ROOT / "cheerpj_driver.py"),
                    str(self.assets) if self.assets is not None else "",
                    str(self.chromium), str(request), str(result)]
            if block_cdn:
                args.append("--block-cdn")
            try:
                with subprocess.Popen(args, cwd=scratch, start_new_session=True,
                                      env={"HOME": directory, "TMPDIR": directory, "PATH": os.defpath},
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL) as child:
                    try:
                        code = child.wait(timeout=deadline)
                    except subprocess.TimeoutExpired:
                        try:
                            with (scratch / "phase").open() as progress:
                                phase = progress.read(120).strip()
                        except OSError:
                            phase = "browser startup"
                        try:
                            with (scratch / "diagnostic").open() as diagnostic:
                                detail = diagnostic.read(256).strip()
                        except OSError:
                            detail = ""
                        message = f"CheerpJ timed out after {deadline}s during {phase}."
                        if detail:
                            message += f" Last browser diagnostic: {detail}"
                        return Result("internal error", stderr=message)
                    finally:
                        if child.poll() is None:
                            try:
                                os.killpg(child.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            child.wait()
                if code:
                    return Result("internal error", stderr="CheerpJ browser driver could not start or run the fixture.")
                return read_result(result, monotonic() - started)
            except (OSError, ValueError, RecursionError):
                return Result("internal error", stderr="Invalid or missing browser result.")
        finally:
            cleanup_scratch(temporary)

    def check(self, *, standalone=False):
        options = {"deadline": 150} if standalone and self.assets is None else {}
        correct = self._run(FIXTURE, "31 11\n", 3, 128, **options)
        if (correct.status, correct.stdout) != ("ok", "42\n"):
            raise RuntimeError(f"CheerpJ demo check failed ({correct.status}): {correct.stderr}")
        invalid = self._run(INVALID, "", 3, 128, **options)
        if invalid.status != "compilation error":
            raise RuntimeError(f"CheerpJ demo syntax check failed ({invalid.status}): {invalid.stderr}")
        if self.assets is None:
            missing = self._run(FIXTURE, "31 11\n", 3, 128, block_cdn=True)
            if (missing.status, missing.stderr) != ("internal error", CDN_LOADER_ERROR) or missing.stdout:
                raise RuntimeError("CheerpJ CDN demo did not report the blocked loader as unavailable.")
