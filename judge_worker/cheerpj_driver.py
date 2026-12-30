"""Start a disposable browser for one trusted CheerpJ demo case."""
import asyncio
import json
import mimetypes
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from playwright.async_api import async_playwright

ORIGIN = "https://aypc-cheerpj.invalid"
PAGE = """<!doctype html><meta charset="utf-8">
<title>AYPC Java demo runner</title>
<script src="/runtime/loader.js"></script>"""
HARNESS = Path(__file__).with_name("cheerpj_probe") / "JudgeHarness.java"
MAX_ASSET_SIZE = 128 * 1024 * 1024


async def serve_asset(route, assets):
    url = urlsplit(route.request.url)
    if (f"{url.scheme}://{url.netloc}" != ORIGIN or route.request.method not in ("GET", "HEAD")):
        await route.abort()
        return
    if url.path == "/":
        await route.fulfill(body=PAGE, content_type="text/html", headers={
            "Content-Security-Policy": "connect-src 'self'; form-action 'none'; object-src 'none'; frame-src 'none'",
        })
        return
    if not url.path.startswith("/runtime/"):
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


async def execute(assets, chromium, params):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=str(chromium), chromium_sandbox=True)
        try:
            context = await browser.new_context(service_workers="block", accept_downloads=False)
            async def route_asset(route):
                await serve_asset(route, assets)

            await context.route("**/*", route_asset)
            await context.route_web_socket("**/*", lambda socket: socket.close())
            page = await context.new_page()
            await page.goto(ORIGIN)
            return await page.evaluate("""
                async ({ source, stdin, harness }) => {
                    await cheerpjInit({ version: 17, status: "none" });
                    cheerpOSAddStringFile("/str/JudgeHarness.java", harness);
                    cheerpOSAddStringFile("/str/Main.java", source);
                    cheerpOSAddStringFile("/str/stdin", stdin);
                    const compiled = await cheerpjRunMain("com.sun.tools.javac.Main", "",
                        "-proc:none", "-d", "/files/", "/str/JudgeHarness.java");
                    if (compiled !== 0) return { status: "internal error", stderr: "Harness compilation failed." };
                    const code = await cheerpjRunMain("JudgeHarness", "/files/");
                    if (code !== 0) return { status: "internal error", stderr: "Harness exited unexpectedly." };
                    const read = async (name, limit) =>
                        (await cjFileBlob("/files/" + name)).slice(0, limit).text();
                    return { status: await read("status", 64), stdout: await read("stdout", 65537),
                             stderr: await read("stderr", 8193) };
                }
            """, {**params, "harness": HARNESS.read_text()})
        finally:
            await browser.close()


async def main():
    assets, chromium, request, result = map(Path, sys.argv[1:])
    reply = await execute(assets, chromium, json.loads(request.read_text()))
    result.write_text(json.dumps(reply))


if __name__ == "__main__":
    asyncio.run(main())
