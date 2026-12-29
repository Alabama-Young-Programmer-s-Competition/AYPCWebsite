"""Standalone organizer-side worker. The Vercel app does not import this package."""
import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class WorkerAPI:
    def __init__(self, origin, secret, allow_local=False):
        url = urlsplit(origin)
        trusted_scheme = url.scheme == "https" or (
            allow_local and url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")
        )
        if not (trusted_scheme and url.hostname and url.username is None and url.password is None
                and url.path in ("", "/") and not url.query and not url.fragment):
            raise ValueError("BACKEND_URL must be an HTTPS origin without a path. Use --allow-local for a loopback demo.")
        if len(secret) < 32 or "\r" in secret or "\n" in secret:
            raise ValueError("Set WORKER_SECRET to the same secret as the backend, at least 32 characters.")
        self.base = origin.rstrip("/") + "/api/v1/judging/worker"
        self.secret = secret
        self.http = build_opener(NoRedirects())

    def post(self, path, payload):
        request = Request(self.base + path, method="POST", data=json.dumps(payload).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.secret,
        })
        with self.http.open(request, timeout=8) as response:
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ValueError("The backend response exceeded the worker's size limit.")
        return json.loads(body)


def work_once(api, sandbox):
    job = api.post("/claim", {})
    if job is None:
        return False
    try:
        outcome = sandbox.run(job["source"], job["stdin"], job["seconds"], job["memory"])
        result = asdict(outcome)
    except Exception:
        # Guest source, input and output never appear in the worker's logs.
        print("Sandbox execution failed. The server will retry the job.", flush=True)
        result = {"status": "internal error"}
    try:
        api.post("/result", {"job_id": job["id"], "lease": job["lease"], **result})
    except HTTPError as error:
        if error.code != 409:
            raise
        print("Job lease expired or changed. Continuing.", flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description="Run AYPC Python tests on the organizer computer.")
    parser.add_argument("--module", type=Path, help="Override the installed CPython WASI module")
    parser.add_argument("--stdlib", type=Path, help="Override the installed CPython WASI lib directory")
    parser.add_argument("--check", action="store_true", help="Test the sandbox without connecting to AYPC")
    parser.add_argument("--allow-local", action="store_true", help="Allow unencrypted connections only to a local demo")
    args = parser.parse_args()
    if bool(args.module) != bool(args.stdlib):
        parser.error("--module and --stdlib must be supplied together")
    try:
        from .runtime import RUNTIME, runtime_files
        from .sandbox import PythonSandbox

        if not args.module and not RUNTIME.is_dir():
            raise ValueError("Install the runtime first with python -m judge_worker.runtime.")
        module, stdlib = (args.module, args.stdlib) if args.module else runtime_files(RUNTIME)
        sandbox = PythonSandbox(module, stdlib)
        sandbox.check()
        print("Python sandbox checks passed.", flush=True)
        if args.check:
            return
        api = WorkerAPI(os.getenv("BACKEND_URL", ""), os.getenv("WORKER_SECRET", ""), args.allow_local)
        print("AYPC Python worker is running. Press Ctrl+C to stop.", flush=True)
        while True:
            try:
                if not work_once(api, sandbox):
                    sleep(3)
            except HTTPError as error:
                if error.code in (401, 403, 404, 409, 422):
                    raise RuntimeError(f"Backend refused the worker (HTTP {error.code}). Check the URL, secret and judge mode.") from None
                print(f"Backend returned HTTP {error.code}. Retrying shortly.", flush=True)
                sleep(5)
            except (URLError, TimeoutError):
                print("AYPC backend unavailable. Retrying shortly.", flush=True)
                sleep(5)
    except KeyboardInterrupt:
        print("AYPC worker stopped.")
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"AYPC worker stopped: {error}\n")


if __name__ == "__main__":
    main()
