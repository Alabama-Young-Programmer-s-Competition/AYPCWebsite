"""Start a disposable browser for one trusted CheerpJ demo case."""
import asyncio
import json
import mimetypes
import re
import sys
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


async def execute(assets, chromium, params, *, stage, report, block_cdn=False):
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
            try:
                stage("Java 17 runtime initialization")
                await page.evaluate('async () => cheerpjInit({ version: 17, status: "none" })')
            except BrowserError:
                return {"status": "internal error", "stderr": "CheerpJ Java 17 runtime initialization failed."}
            stage("javac harness compilation")
            compiled = await page.evaluate("""
                async ({ source, stdin, harness }) => {
                    cheerpOSAddStringFile("/str/JudgeHarness.java", harness);
                    cheerpOSAddStringFile("/str/Main.java", source);
                    cheerpOSAddStringFile("/str/stdin", stdin);
                    return await cheerpjRunMain("com.sun.tools.javac.Main", "",
                        "-proc:none", "-encoding", "UTF-8", "-d", "/files/aypc-harness",
                        "/str/JudgeHarness.java");
                }
            """, {**params, "harness": HARNESS.read_text()})
            if compiled != 0:
                return {"status": "internal error", "stderr": "Harness compilation failed."}
            stage("Java fixture compilation and execution")
            return await page.evaluate("""
                async () => {
                    const code = await cheerpjRunMain("JudgeHarness", "/files/aypc-harness");
                    if (code !== 0) return { status: "internal error", stderr: "Harness exited unexpectedly." };
                    const read = async (name, limit) =>
                        (await cjFileBlob("/files/" + name)).slice(0, limit).text();
                    return { status: await read("status", 64), stdout: await read("stdout", 65537),
                             stderr: await read("stderr", 8193) };
                }
            """)
        except BrowserError as error:
            detail = str(error).partition("\n")[0][:240]
            return {"status": "internal error", "stderr": f"CheerpJ browser operation failed: {detail}"}
        finally:
            stage("Chromium shutdown")
            await browser.close()


async def main():
    assets_arg, chromium, request, result, *options = sys.argv[1:]
    assets = Path(assets_arg) if assets_arg else None
    result_path = Path(result)
    progress = result_path.with_name("phase")
    diagnostics = result_path.with_name("diagnostic")
    reply = await execute(assets, Path(chromium), json.loads(Path(request).read_text()),
                          stage=progress.write_text, report=diagnostics.write_text,
                          block_cdn=options == ["--block-cdn"])
    result_path.write_text(json.dumps(reply))


if __name__ == "__main__":
    asyncio.run(main())
