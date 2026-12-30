"""Disposable CheerpJ browsers for trusted fixtures or administrator-reviewed source."""
import asyncio
import base64
import json
import mimetypes
import re
import sys
from collections import Counter
from time import monotonic
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ORIGIN = "https://aypc-cheerpj.invalid"
CDN_ORIGIN = "https://cjrtnc.leaningtech.com"
CDN_LOADER = CDN_ORIGIN + "/5.1/loader.js"
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="color-scheme" content="light dark">
<title>AYPC Java demo runner</title>
<main><h1>AYPC Java fixture runner</h1>
<p>Built with</p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="/cheerpj-logo-light.png">
  <img src="/cheerpj-logo-dark.png" alt="CheerpJ" width="176" height="50">
</picture></main>
<script src="{loader}"></script>"""
HARNESS = Path(__file__).with_name("cheerpj_probe") / "JudgeHarness.java"
LOGOS = {f"/cheerpj-logo-{variant}.png" for variant in ("light", "dark")}
MAX_ASSET_SIZE = 128 * 1024 * 1024


async def serve_asset(route, assets, *, block_cdn=False, report=lambda message: None):
    url = urlsplit(route.request.url)
    origin = f"{url.scheme}://{url.netloc}"
    if route.request.method not in ("GET", "HEAD"):
        await route.abort()
        return
    if origin == CDN_ORIGIN and assets is None:
        if block_cdn:
            await route.fulfill(status=503, body="Synthetic CDN outage")
            return
        # Fetch directly from the vendor and do not follow redirects.
        options = {"max_redirects": 0, "timeout": 15000}
        if route.request.headers.get("range"):
            # Byte offsets refer to the raw runtime file, not a compressed representation.
            options["headers"] = {**route.request.headers, "accept-encoding": "identity"}
        response = await route.fetch(**options)
        try:
            if response.status >= 300:
                report(f"CDN HTTP {response.status} for {url.path[:140]}")
            if 300 <= response.status < 400:
                await route.abort()
            else:
                await route.fulfill(response=response)
        finally:
            await response.dispose()
        return
    if origin != ORIGIN:
        await route.abort()
        return
    if url.path == "/":
        loader = CDN_LOADER if assets is None else "/runtime/loader.js"
        connect = f"'self' {CDN_ORIGIN}" if assets is None else "'self'"
        # The hosted Java runtime loads a vendor frame during javac startup.
        frames = CDN_ORIGIN if assets is None else "'none'"
        await route.fulfill(body=PAGE.format(loader=loader), content_type="text/html", headers={
            "Content-Security-Policy": f"connect-src {connect}; form-action 'none'; object-src 'none'; frame-src {frames}",
            "Referrer-Policy": "no-referrer",
        })
        return
    if url.path in LOGOS:
        await route.fulfill(path=HARNESS.parent / url.path[1:], content_type="image/png")
        return
    if assets is None or not url.path.startswith("/runtime/"):
        await route.fulfill(status=404)
        return
    relative = PurePosixPath(unquote(url.path[len("/runtime/"):]))
    path = (assets / relative).resolve()
    if not path.is_relative_to(assets) or not path.is_file():
        await route.fulfill(status=404)
        return
    size = path.stat().st_size
    if size > MAX_ASSET_SIZE:
        await route.fulfill(status=413)
        return
    start, stop = 0, size
    status = 200
    headers = {"Accept-Ranges": "bytes"}
    byte_range = route.request.headers.get("range")
    if byte_range:
        match = re.fullmatch(r"bytes=(\d{1,12})-(\d{0,12})", byte_range)
        if match:
            start = int(match[1])
            stop = min(int(match[2]) + 1, size) if match[2] else size
        if not match or not 0 <= start < stop:
            await route.fulfill(status=416, headers={"Content-Range": f"bytes */{size}"})
            return
        status = 206
        headers["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"
    headers["Content-Length"] = str(stop - start)
    with path.open("rb") as stream:
        stream.seek(start)
        body = stream.read(stop - start) if route.request.method == "GET" else b""
    await route.fulfill(status=status, headers=headers, body=body,
                        content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")


class MemoryMonitorError(Exception):
    pass


class RendererLimitExceeded(Exception):
    pass


async def renderer_rss_kib(session):
    """Sample only the disposable Chromium instance's renderer processes on macOS."""
    info = await session.send("SystemInfo.getProcessInfo")
    pids = {item["id"] for item in info["processInfo"] if item["type"].lower() == "renderer"}
    if not pids or any(type(pid) is not int or pid <= 0 for pid in pids):
        raise MemoryMonitorError("Chromium reported no usable renderer IDs.")
    try:
        process = await asyncio.create_subprocess_exec(
            "/bin/ps", "-p", ",".join(map(str, sorted(pids))), "-o", "pid=,rss=",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            output, _ = await asyncio.wait_for(process.communicate(), 1)
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()
        readings = {}
        for line in output.splitlines():
            pid, rss = map(int, line.split())
            readings[pid] = rss
    except (OSError, ValueError, asyncio.TimeoutError) as error:
        raise MemoryMonitorError("Cannot read renderer memory with macOS ps.") from error
    if process.returncode or readings.keys() != pids or min(readings.values()) <= 0:
        raise MemoryMonitorError("Incomplete renderer memory sample.")
    return sum(readings.values())


async def guarded_evaluation(page, script, limit_mib):
    session = await page.context.browser.new_browser_cdp_session()
    try:
        ceiling = await renderer_rss_kib(session) + limit_mib * 1024
        task = asyncio.create_task(page.evaluate(script))
        try:
            while True:
                await asyncio.wait({task}, timeout=0.15)
                if await renderer_rss_kib(session) > ceiling:
                    raise RendererLimitExceeded
                if task.done():
                    return task.result()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    finally:
        await session.detach()


RUN_MAIN = '() => cheerpjRunMain("JudgeHarness", "/files/aypc-harness", "run")'


async def compile_fixture(page, stage):
    stage("Java fixture compilation")
    compiled = await page.evaluate("""
        async () => {
            const code = await cheerpjRunMain("JudgeHarness", "/files/aypc-harness", "compile");
            if (code !== 0) return "internal error";
            return (await cjFileBlob("/files/status")).slice(0, 64).text();
        }
    """)
    return compiled


async def export_fixture(page, stage):
    status = await compile_fixture(page, stage)
    if status != "compiled":
        if status in ("compilation error", "output limit"):
            return await read_output(page)
        return {"status": "internal error", "stderr": "Fixture compilation failed."}
    stage("Java class transfer")
    manifest = await page.evaluate("""async () => {
        const file = await cjFileBlob("/files/class-names");
        return file.size <= 11000 ? file.text() : "";
    }""")
    names = manifest.splitlines()
    if ("Main.class" not in names or len(names) > 64 or len(set(names)) != len(names)
            or any(not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]{0,159}[.]class", name) for name in names)):
        return {"status": "compilation error", "stderr": "Use Main in the default package (maximum 64 classes)."}
    total = 0
    classes = []
    for name in names:
        encoded = await page.evaluate("""
            async name => {
                const file = await cjFileBlob("/files/aypc-classes/" + name);
                if (file.size > 32768) return null;
                return btoa(String.fromCharCode(...new Uint8Array(await file.arrayBuffer())));
            }
        """, name)
        try:
            if not isinstance(encoded, str) or len(encoded) > 43692:
                raise ValueError
            data = base64.b64decode(encoded, validate=True)
            if not data.startswith(bytes.fromhex("cafebabe 0000 003d")) or len(data) > 32768:
                raise ValueError
        except ValueError:
            return {"status": "internal error", "stderr": "Expected bounded Java 17 fixture classes."}
        total += len(data)
        if total > 262144:
            return {"status": "output limit"}
        classes.append(name + ":" + encoded)
    return {"status": "compiled", "classes": "\n".join(classes)}


async def run_fixture(page, stdin, seconds, stage, *, offline_execution=False, sleep_control=False,
                      memory_mib=None, classes=None):
    if classes is None:
        compiled = await compile_fixture(page, stage)
    else:
        stage("fresh Java execution runtime")
        prepared = await page.evaluate('() => cheerpjRunMain("JudgeHarness", "/files/aypc-harness", "prepare")')
        if prepared != 0:
            return {"status": "internal error", "stderr": "Execution runtime preparation failed."}
        compiled = "compiled"
    if compiled == "compiled":
        blocked = 0
        vendor_requests = 0
        asset_types = set()
        denied_ranges = Counter()
        control_ranges = Counter()

        async def deny_request(route):
            nonlocal blocked, vendor_requests
            blocked += 1
            if route.request.url.startswith(CDN_ORIGIN + "/"):
                vendor_requests += 1
                # Classify requests without reporting untrusted URLs, paths or query strings.
                suffix = PurePosixPath(urlsplit(route.request.url).path).suffix.lower()
                asset_types.add(suffix if suffix in {".jar", ".js", ".wasm", ".class", ".bin"} else "other")
                if "range" in route.request.headers:
                    asset_types.add("byte-range")
                    # Compare only within this browser. Never persist URLs or request headers.
                    denied_ranges[route.request.url, route.request.headers["range"]] += 1
            await route.abort()

        if offline_execution or classes is not None:
            # Context routes also cover frames. Override the CDN handler before adding stdin.
            await page.context.route("**/*", deny_request)
        if classes is not None:
            stage("offline Java class import")
            code = await page.evaluate("""
                async classes => {
                    cheerpOSAddStringFile("/str/fixture-classes", classes);
                    return await cheerpjRunMain("JudgeHarness", "/files/aypc-harness", "restore");
                }
            """, classes)
            if code != 0:
                return {"status": "internal error", "stderr": "Offline class import failed."}
        stage("Java fixture execution")
        await page.evaluate('input => { cheerpOSAddStringFile("/str/stdin", input); }', stdin)
        if sleep_control and offline_execution:
            stage("offline four-second sleep control")
            started = monotonic()
            try:
                code = await asyncio.wait_for(page.evaluate(RUN_MAIN), timeout=8)
            except asyncio.TimeoutError:
                return {"status": "internal error", "stderr":
                        f"Offline sleep control did not finish in 8s ({blocked} requests blocked)."}
            control = await read_output(page)
            if (code != 0 or control.get("status") != "ok" or control.get("stdout") != "awake\n"
                    or monotonic() - started < 3.9):
                return {"status": "internal error", "stderr": "Offline sleep control failed."}
            control_ranges = denied_ranges.copy()
            denied_ranges.clear()
            blocked = vendor_requests = 0
            asset_types.clear()
            stage("one-second sleep cutoff")
        try:
            execution = (guarded_evaluation(page, RUN_MAIN, memory_mib)
                         if memory_mib is not None else page.evaluate(RUN_MAIN))
            code = await asyncio.wait_for(execution, timeout=seconds)
        except RendererLimitExceeded:
            return {"status": "memory limit"}
        except MemoryMonitorError as error:
            return {"status": "internal error", "stderr": str(error)}
        except asyncio.TimeoutError:
            message = f"Java run exceeded {seconds:g}s after compilation."
            if offline_execution:
                message += f" Blocked {blocked} browser requests, including {vendor_requests} to the CDN."
                if asset_types:
                    message += " Request types: " + ", ".join(sorted(asset_types)) + "."
            # Only the standalone probe has a successful same-input control.
            # New dependencies or non-range requests still invalidate the measurement.
            inconclusive = blocked != denied_ranges.total() or not denied_ranges <= control_ranges
            return {"status": "internal error" if inconclusive else "timeout", "stderr": message}
        if code != 0:
            return {"status": "internal error", "stderr": "Harness exited unexpectedly."}
    elif compiled not in ("compilation error", "output limit"):
        return {"status": "internal error", "stderr": "Unexpected Java compiler status."}
    stage("Java result collection")
    return await read_output(page)


async def read_output(page):
    return await page.evaluate("""
        async () => {
            const read = async (name, limit) =>
                (await cjFileBlob("/files/" + name)).slice(0, limit).text();
            return { status: await read("status", 64), stdout: await read("stdout", 65537),
                     stderr: await read("stderr", 8193) };
        }
    """)


async def execute(assets, chromium, params, *, stage, report, block_cdn=False, offline_execution=False):
    from playwright.async_api import Error as BrowserError, async_playwright

    stage("Chromium launch")
    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch(executable_path=str(chromium), chromium_sandbox=True,
                                                       timeout=15000)
        except BrowserError as error:
            detail = str(error).partition("\n")[0][:240]
            return {"status": "internal error", "stderr": f"Chromium launch failed: {detail}"}
        try:
            context = await browser.new_context(service_workers="block", accept_downloads=False)
            loader_requested = False

            async def route_asset(route):
                nonlocal loader_requested
                if route.request.url == CDN_LOADER:
                    loader_requested = True
                try:
                    await serve_asset(route, assets, block_cdn=block_cdn, report=report)
                except BrowserError:
                    if urlsplit(route.request.url).netloc == urlsplit(CDN_ORIGIN).netloc:
                        report("CDN request failed for " + urlsplit(route.request.url).path[:140])
                    await route.abort()

            await context.route("**/*", route_asset)
            async def close_socket(socket):
                await socket.close()

            await context.route_web_socket("**/*", close_socket)
            page = await context.new_page()
            page.on("pageerror", lambda error: report("Browser error: " + str(error).split("\n")[0][:160]))
            def report_console(message):
                if message.type == "error" and not message.text.startswith("Failed to load resource"):
                    report("Browser console: " + message.text.partition("\n")[0][:160])

            page.on("console", report_console)
            stage("runner page and loader")
            await page.goto(ORIGIN, wait_until="domcontentloaded")
            if not await page.evaluate("typeof cheerpjInit === 'function'"):
                message = ("CheerpJ CDN loader unavailable." if assets is None and loader_requested
                           else "CheerpJ loader did not initialize.")
                return {"status": "internal error", "stderr": message}
            fresh = await page.evaluate("""() => {
                const marker = "aypc-fixture-started";
                if (localStorage.getItem(marker) !== null) return false;
                localStorage.setItem(marker, "1");
                return localStorage.getItem(marker) === "1";
            }""")
            if not fresh:
                return {"status": "internal error", "stderr": "Browser fixture storage was reused."}
            try:
                stage("Java 17 runtime initialization")
                await page.evaluate('async () => cheerpjInit({ version: 17, status: "none" })')
            except BrowserError:
                return {"status": "internal error", "stderr": "CheerpJ Java 17 runtime initialization failed."}
            stage("javac harness compilation")
            compiled = await page.evaluate("""
                async ({ source, harness }) => {
                    cheerpOSAddStringFile("/str/JudgeHarness.java", harness);
                    if (source !== null) cheerpOSAddStringFile("/str/Main.java", source);
                    return await cheerpjRunMain("com.sun.tools.javac.Main", "",
                        "-proc:none", "-encoding", "UTF-8", "-d", "/files/aypc-harness",
                        "/str/JudgeHarness.java");
                }
            """, {"source": params.get("source"), "harness": HARNESS.read_text()})
            if compiled != 0:
                return {"status": "internal error", "stderr": "Harness compilation failed."}
            if params.get("compile_only"):
                return await export_fixture(page, stage)
            return await run_fixture(page, params["stdin"], params["seconds"], stage,
                                     offline_execution=offline_execution, sleep_control=params.get("sleep_control", False),
                                     memory_mib=params["memory"] if params.get("memory_guard") else None,
                                     classes=params.get("classes"))
        except BrowserError as error:
            detail = str(error).partition("\n")[0][:240]
            return {"status": "internal error", "stderr": f"CheerpJ browser operation failed: {detail}"}
        finally:
            stage("Chromium shutdown")
            await browser.close()


async def run_case(assets, chromium, params, **options):
    if params.get("reviewed") and (not params.get("split") or not params.get("memory_guard")
                                   or assets is not None or params.get("sleep_control")):
        return {"status": "internal error"}
    if not params.get("split"):
        return await execute(assets, chromium, params, **options)
    if not options.get("offline_execution"):
        return {"status": "internal error", "stderr": "Separate browsers require offline execution."}
    # The first browser exits before the second starts. Pass explicit fields to each.
    compilation = {"source": params["source"], "compile_only": True}
    result = await execute(assets, chromium, compilation, **options)
    if result["status"] != "compiled":
        return result
    execution = {key: params[key] for key in ("stdin", "seconds", "memory", "memory_guard")}
    execution["classes"] = result["classes"]
    if params.get("sleep_control"):
        execution["sleep_control"] = True
    return await execute(assets, chromium, execution, **options)


async def main():
    assets_arg, chromium, request, result, *options = sys.argv[1:]
    assets = Path(assets_arg) if assets_arg else None
    result_path = Path(result)
    progress = result_path.with_name("phase")
    diagnostics = result_path.with_name("diagnostic")
    reply = await run_case(assets, Path(chromium), json.loads(Path(request).read_text()),
                          stage=progress.write_text, report=diagnostics.write_text,
                          block_cdn="--block-cdn" in options, offline_execution="--offline-execution" in options)
    result_path.write_text(json.dumps(reply))


if __name__ == "__main__":
    asyncio.run(main())
