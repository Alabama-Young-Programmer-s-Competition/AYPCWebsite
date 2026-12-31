"""Standalone organizer-side worker. The Vercel app does not import this package."""
import argparse
from getpass import getpass
import json
import os
import sys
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
    def __init__(self, origin, secret, allow_local=False, languages=("python",), *, reviewed_java=False):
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
        self.languages = tuple(languages)
        self.reviewed_java = reviewed_java
        if reviewed_java and (url.scheme != "https" or "java" not in self.languages):
            raise ValueError("Reviewed Java requires a verified HTTPS site and Java support.")
        self.http = build_opener(NoRedirects())

    def preflight(self):
        try:
            reply = self.post("/preflight", {"languages": list(self.languages)})
        except HTTPError as error:
            hint = {403: "Check WORKER_SECRET.", 404: "Check the API URL and deploy the updated backend.",
                    409: "Set JUDGE_PROVIDER=worker on the backend.", 422: "Check the requested languages."}
            raise RuntimeError(f"Worker preflight failed (HTTP {error.code}). " +
                               hint.get(error.code, "Check the backend and database migrations.")) from None
        except (URLError, TimeoutError, ValueError):
            raise RuntimeError("Worker preflight failed. Check the API origin and network connection.") from None
        if reply != {"ready": True, "languages": sorted(set(self.languages)), "demo": False}:
            raise RuntimeError("Expected a non-demo AYPC worker API with matching language support.")

    def post(self, path, payload):
        if self.reviewed_java and path in ("/preflight", "/claim"):
            payload = {**payload, "reviewed_java": True}
        request = Request(self.base + path, method="POST", data=json.dumps(payload).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.secret,
        })
        with self.http.open(request, timeout=8) as response:
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ValueError("The backend response exceeded the worker's size limit.")
        return json.loads(body)


def work_once(api, sandboxes):
    job = api.post("/claim", {"languages": list(api.languages)})
    if job is None:
        return False
    try:
        sandbox = sandboxes[job.get("language", "python")]
        if job.get("language") == "java" and getattr(api, "reviewed_java", False) is True:
            if job.get("reviewed_java") is not True:
                raise ValueError("Missing Java review.")
            outcome = sandbox.run_reviewed(job["source"], job["stdin"], job["seconds"], job["memory"])
        elif job.get("language") in ("c", "cpp"):
            outcome = sandbox.run(job["source"], job["stdin"], job["seconds"], job["memory"], job["language"])
        else:
            outcome = sandbox.run(job["source"], job["stdin"], job["seconds"], job["memory"])
        result = asdict(outcome)
    except Exception:
        # Guest source, input and output never appear in the worker's logs.
        print("Sandbox execution failed. The server will retry the job.", flush=True)
        result = {"status": "internal error"}
    payload = {"job_id": job["id"], "lease": job["lease"], **result}
    for attempt in range(2):
        try:
            api.post("/result", payload)
            break
        except HTTPError as error:
            if error.code == 409:
                print("Job already recorded or lease expired. Continuing.", flush=True)
                break
            if attempt or error.code < 500:
                raise
        except (URLError, TimeoutError):
            if attempt:
                raise
    return True


def main():
    parser = argparse.ArgumentParser(description="Run AYPC WebAssembly language workers on the organizer computer.")
    parser.add_argument("--module", type=Path, help="Override the installed CPython WASI module")
    parser.add_argument("--stdlib", type=Path, help="Override the installed CPython WASI lib directory")
    parser.add_argument("--llvm", type=Path, help="Enable C and C++ using a verified WASI LLVM toolchain directory")
    parser.add_argument("--java", type=Path, help="Check and enable a Java 17 WASI distribution")
    cheerpj = parser.add_mutually_exclusive_group()
    cheerpj.add_argument("--cheerpj-assets", type=Path, help="Use an authorized local CheerpJ bundle for demo fixtures")
    cheerpj.add_argument("--cheerpj-cdn", action="store_true", help="Use the CheerpJ 5.1 CDN for demo fixtures")
    parser.add_argument("--chromium", type=Path, help="Chromium executable for the CheerpJ demo")
    parser.add_argument("--check", action="store_true", help="Test the sandbox without connecting to AYPC")
    parser.add_argument("--allow-local", action="store_true", help="Allow unencrypted connections only to a local demo")
    parser.add_argument("--site", metavar="HTTPS_ORIGIN",
                        help="Verify the deployed backend before starting. Prompts for a hidden worker secret.")
    parser.add_argument("--preflight", action="store_true", help="With --site, verify setup and exit without claiming jobs")
    parser.add_argument("--reviewed-java", action="store_true",
                        help="Use separate CheerpJ browsers on a Mac for admin-approved Java only")
    args = parser.parse_args()
    if args.reviewed_java and (not args.site or sys.platform != "darwin"):
        parser.error("--reviewed-java requires --site on macOS")
    if args.preflight and not args.site:
        parser.error("--preflight requires --site")
    if args.site and (args.check or args.allow_local or args.java or args.cheerpj_assets or args.cheerpj_cdn):
        parser.error("Use --reviewed-java with --site. Local fixture flags cannot connect to the site.")
    if bool(args.module) != bool(args.stdlib):
        parser.error("--module and --stdlib must be supplied together")
    browser_demo = args.cheerpj_assets is not None or args.cheerpj_cdn
    if browser_demo != bool(args.chromium):
        parser.error("Supply --chromium with either --cheerpj-assets or --cheerpj-cdn")
    if browser_demo and (args.java or not (args.check or args.allow_local)):
        parser.error("CheerpJ requires a local demo or --check and cannot be combined with --java")
    try:
        if browser_demo:
            from .cheerpj import CheerpJDemo, require_loopback

            if not args.check:
                require_loopback(os.getenv("BACKEND_URL", ""))
            browser = CheerpJDemo(args.cheerpj_assets, args.chromium)
            browser.check(standalone=args.check)
            if args.check:
                print("CheerpJ Java demo checks passed.", flush=True)
                return
        from .runtime import RUNTIME, runtime_files
        from .sandbox import PythonSandbox

        if not args.module and not RUNTIME.is_dir():
            raise ValueError("Install the runtime first with python -m judge_worker.runtime.")
        module, stdlib = (args.module, args.stdlib) if args.module else runtime_files(RUNTIME)
        sandboxes = {"python": PythonSandbox(module, stdlib)}
        sandboxes["python"].check()
        if args.llvm:
            from .compiled import CFamilySandbox

            compiled = CFamilySandbox(args.llvm)
            compiled.check("c")
            compiled.check("cpp")
            sandboxes.update(c=compiled, cpp=compiled)
        if args.java:
            from .java import JavaSandbox

            java = JavaSandbox(args.java)
            java.check()
            sandboxes["java"] = java
        if browser_demo:
            sandboxes["java"] = browser
        if args.reviewed_java:
            from .cheerpj import CheerpJDemo
            browsers = Path(__file__).parent / ".venv" / "browsers"
            chromium = next(browsers.rglob("chrome-headless-shell"), None)
            if not chromium:
                raise ValueError("Chromium headless shell missing from the worker environment.")
            reviewed = CheerpJDemo(None, chromium, offline_execution=True, memory_guard=True, split=True)
            reviewed.check(standalone=True)
            sandboxes["java"] = reviewed
        print("Sandbox checks passed for: " + ", ".join(sandboxes), flush=True)
        if args.check:
            return
        if args.site:
            if not sys.stdin.isatty():
                raise ValueError("Run --site in an interactive terminal for hidden secret entry.")
            if not args.site.startswith("https://"):
                raise ValueError("Provide the HTTPS backend origin for --site.")
            secret = getpass(f"Worker secret for {args.site}: ")
            api = WorkerAPI(args.site, secret, languages=tuple(sandboxes), reviewed_java=args.reviewed_java)
            api.preflight()
            print("API authentication, worker mode and queue schema checks passed.", flush=True)
            if args.preflight:
                return
        else:
            api = WorkerAPI(os.getenv("BACKEND_URL", ""), os.getenv("WORKER_SECRET", ""), args.allow_local,
                            tuple(sandboxes))
        print("AYPC worker is running for " + ", ".join(sandboxes) + ". Press Ctrl+C to stop.", flush=True)
        while True:
            try:
                if not work_once(api, sandboxes):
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
    except (EOFError, ImportError, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"AYPC worker stopped: {error}\n")


if __name__ == "__main__":
    main()
