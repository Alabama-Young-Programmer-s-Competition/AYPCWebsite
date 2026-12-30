"""Run synthetic programming competition submissions through a disposable local AYPC site."""
import argparse
import asyncio
import csv
import io
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import URLError

from playwright.sync_api import expect, sync_playwright

from .cheerpj import CheerpJDemo, FERRY_FIXTURE, require_loopback
from .rehearsal_cases import CASES, SOLUTIONS, WRONG, RehearsalAPI, wasi_sandboxes
from .worker import work_once

ROOT = Path(__file__).resolve().parents[1]


def upload(page, language, source):
    page.click('#workspace-nav [data-go="Problems"]')
    page.click('[data-go="Solve/ferry"]')
    page.wait_for_selector("#editor .monaco-editor")
    page.select_option("#language", language)
    if language == "python" and source != WRONG:
        page.once("dialog", lambda dialog: dialog.accept())
    page.set_input_files("#upload", {
        "name": SOLUTIONS[language][0], "mimeType": "text/plain", "buffer": source.encode(),
    })
    page.wait_for_function("source => Object.values(localStorage).includes(source)", arg=source)
    with page.expect_response(lambda r: r.url.endswith("/submissions") and r.request.method == "POST") as sent:
        page.click('[data-action="submit"]')
    if sent.value.status != 202:
        raise RuntimeError(f"Submission failed with HTTP {sent.value.status}")
    return sent.value.json()["id"]


def judge_cases(api, sandboxes, language, source):
    api.expected = (language, source)
    try:
        for case in range(1, len(CASES) + 1):
            print(f"Judging {language} case {case}/{len(CASES)}…", flush=True)
            if not work_once(api, sandboxes):
                raise RuntimeError("Expected a queued Ferry Tickets case.")
    finally:
        api.expected = None


def check_competition(page, origin, api, sandboxes):
    full = "python" in sandboxes
    root = origin + "/api/v1/competitions/invitational"

    def request(user, path, data=None, status=200):
        response = page.request.fetch(root + path, method="GET" if data is None else "POST",
                                      headers={"Authorization": "Bearer " + user}, data=data,
                                      max_redirects=0, timeout=8000)
        if response.status != status:
            raise RuntimeError(f"{user} {path} expected HTTP {status}, got {response.status}")
        return response

    def action(name):
        request("admin", "/actions", {"action": name})

    def verify_score(user, score):
        rows = request(user, "/leaderboard").json()
        team = next(r for r in rows if r["id"] == "red")
        if (team["score"], team["solved"]) != (score, int(score > 0)):
            raise RuntimeError(f"Unexpected {user} standings, expected {score} points.")

    def submit(language, source, correct=True):
        sid = upload(page, language, source)
        judge_cases(api, sandboxes, language, source)
        button = page.locator(f'[data-action="inspect"][data-id="{sid}"]')
        expect(button).to_have_text("Accepted" if correct else "Wrong Answer", timeout=15000)
        expect(button.locator("xpath=ancestor::tr/td[last()]")).to_have_text("2/2" if correct else "0/2")
        return sid

    if full:
        request("student", "/problems/ferry/tests", status=403)
        request("student", "/actions", {"action": "end"}, status=403)
        submit("python", WRONG, correct=False)
        verify_score("student", 0)
        action("freeze")

    java_id = submit("java", FERRY_FIXTURE)
    if full:
        request("rival", "/submissions/" + java_id, status=403)
        if "results" in request("student", "/submissions/" + java_id).json():
            raise RuntimeError("Private test details visible to student.")
        verify_score("student", 0)
        verify_score("admin", 100)
        action("unfreeze")
        for language in ("python", "c", "cpp"):
            sid = submit(language, SOLUTIONS[language][1])
            verify_score("student", 100)
            if language == "python":
                request("admin", f"/submissions/{sid}/rejudge", {})
                judge_cases(api, sandboxes, language, SOLUTIONS[language][1])
                if request("student", f"/submissions/{sid}").json()["verdict"] != "Accepted":
                    raise RuntimeError("Rejudge did not restore the accepted verdict.")
                verify_score("student", 100)
        action("end")
        request("student", "/submissions", {"problem_id": "ferry", "language": "python",
                                             "source": WRONG, "request_id": "after-end"}, status=403)
        action("publish")
        request("student", "/leaderboard/export", status=403)
        csv_text = request("admin", "/leaderboard/export").text()
        team = next(row for row in csv.DictReader(io.StringIO(csv_text)) if row["Team"] == "Redstone Rovers")
        if (team["Rank"], team["Score"], team["Solved"]) != ("1", "100", "1"):
            raise RuntimeError("Final CSV disagrees with the leaderboard.")
        request("admin", f"/submissions/{java_id}/rejudge", {}, status=403)
        print("PASS — privacy, freeze, rejudge, publication and CSV export", flush=True)

    page.click('#workspace-nav [data-go="Leaderboard"]')
    cells = page.locator("tr.highlight td")
    expect(cells.nth(0)).to_have_text("#1")
    expect(cells.nth(1)).to_have_text("Redstone Rovers")
    expect(cells.nth(3)).to_have_text("100")
    expect(cells.nth(4)).to_have_text("1")
    print("PASS — " + ", ".join(sandboxes) + " Accepted · Redstone Rovers · #1 · 100 points · 1 solved")


def exercise_portal(origin, chromium, api, sandboxes):
    require_loopback(origin)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(chromium), chromium_sandbox=True)
        try:
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(15000)
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(origin + "/") else route.abort())
            page.goto(origin + "/portal/")
            page.click('[data-user="student"]')
            check_competition(page, origin, api, sandboxes)
        finally:
            browser.close()


async def check_memory_guard(chromium):
    from playwright.async_api import async_playwright
    from .cheerpj_driver import guarded_evaluation, RendererLimitExceeded

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=str(chromium), chromium_sandbox=True)
        try:
            page = await browser.new_page()
            if await guarded_evaluation(page, "() => 42", 128) != 42:
                raise RuntimeError("Memory monitor failed the small control.")
            try:
                await guarded_evaluation(page, """() => {
                    window.fixtureBuffer = new Uint8Array(24 * 1024 * 1024).fill(1);
                    return new Promise(resolve => setTimeout(resolve, 1500));
                }""", 8)
            except RendererLimitExceeded:
                print("Renderer memory check passed.", flush=True)
                return
            raise RuntimeError("Memory monitor missed the synthetic 24 MiB allocation.")
        finally:
            await browser.close()


def main():
    if os.getenv("VERCEL"):
        raise SystemExit("Local test only.")
    chromium = next((ROOT / "judge_worker/.venv/browsers").rglob("chrome-headless-shell"), None)
    if not chromium:
        raise SystemExit("Missing Chromium headless shell in judge_worker/.venv/browsers.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-execution", action="store_true",
                        help="Block new browser HTTP requests after compiling each Java fixture")
    parser.add_argument("--memory-guard", action="store_true",
                        help="Check and monitor post-compilation renderer RSS growth on macOS")
    parser.add_argument("--full", action="store_true",
                        help="Run all four languages, privacy and final results checks with both guards")
    parser.add_argument("--split-check", action="store_true",
                        help="Check CheerpJ compilation and execution in separate browsers, then exit")
    args = parser.parse_args()
    if args.full and args.split_check:
        parser.error("Choose either --full or --split-check")
    if args.full or args.split_check:
        args.offline_execution = args.memory_guard = True
    if args.memory_guard:
        if sys.platform != "darwin":
            parser.error("--memory-guard requires macOS")
        asyncio.run(asyncio.wait_for(check_memory_guard(chromium), 30))
    java = CheerpJDemo(None, chromium, offline_execution=args.offline_execution,
                       memory_guard=args.memory_guard, split=args.split_check)
    if args.split_check:
        print("Checking separate Java 17 compiler and execution browsers…", flush=True)
        java.check(standalone=True)
        print("PASS — Java 17 record, stdin/stdout, malformed source and blocked loader", flush=True)
        return
    sandboxes = {"java": java}
    if args.full:
        sandboxes.update(wasi_sandboxes())
        if java.run(FERRY_FIXTURE, "99 99", 2, 128).status != "runtime error":
            raise RuntimeError("Unapproved Java input was not rejected.")
        if java.run("class Main {}", "15 1", 2, 128).status != "compilation error":
            raise RuntimeError("Unapproved Java source was not rejected.")
    with TemporaryDirectory(prefix="aypc-java-site-") as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        public = str(Path(tmp) / "public")
        env = dict(os.environ, AYPC_FIXTURE_DIR=public,
                   PATH=str(ROOT / "frontend/node_modules/.bin") + os.pathsep + os.environ["PATH"])
        subprocess.run(["node", "build.mjs", "--java-fixture"],
                       cwd=ROOT / "frontend", env=env, check=True, timeout=90)
        print("Checking the Java 17 CDN runner…", flush=True)
        java.check(standalone=True)
        print("Checking Java output and wall-time limits…", flush=True)
        java.check_limits()
        secret = secrets.token_hex(32)
        env.update(APP_ENV="development", LOCAL_DEMO="1", JUDGE_PROVIDER="worker",
                   WORKER_SECRET=secret, DEMO_DB=str(Path(tmp) / "demo.sqlite"), FRONTEND_ORIGINS=origin)
        api = RehearsalAPI(origin, secret, languages=tuple(sandboxes))
        fd = listener.fileno()
        with subprocess.Popen([".venv/bin/python", "java_fixture_site.py", str(fd)],
                              cwd=ROOT / "backend", pass_fds=(fd,), env=env) as server:
            try:
                listener.close()
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError("Local demo server exited during startup.")
                    try:
                        if api.post("/claim", {"languages": list(sandboxes)}) is not None:
                            raise RuntimeError("Expected an empty queue.")
                        break
                    except URLError:
                        sleep(0.1)
                else:
                    raise RuntimeError("Local demo server did not respond.")
                print("Submitting fixtures through the local student portal…", flush=True)
                exercise_portal(origin, chromium, api, sandboxes)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()


if __name__ == "__main__":
    main()
