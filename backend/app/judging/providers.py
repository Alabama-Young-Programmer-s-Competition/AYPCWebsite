import base64
import os
import re
from typing import Protocol

from app.db import local
from app.services.scoring import ERROR

LANGUAGES = {
    "python": dict(name="Python 3", extension=".py", editor="python", match=r"^Python (?:\(3|3\b)", preferred=""),
    "c": dict(name="C", extension=".c", editor="c", match=r"^C(?:17)? \(", preferred="C17"),
    "cpp": dict(name="C++", extension=".cpp", editor="cpp", match=r"^C\+\+(?:17)? \(", preferred="C++17"),
    "java": dict(name="Java", extension=".java", editor="java", match=r"^Java (?:\(|\d)", preferred="17"),
}


def discover(available):
    found = {}
    for key, lang in LANGUAGES.items():
        choices = [a for a in available if isinstance(a.get("id"), int) and a["id"] > 0
                   and re.match(lang["match"], a.get("name", ""))]
        if choices:
            found[key] = max(choices, key=lambda a: (lang["preferred"] in a["name"],
                                                     tuple(map(int, re.findall(r"\d+", a["name"])))))
    return found


def matches(actual, expected, mode):
    if mode == "exact":
        return actual == expected
    if mode == "tokens":
        return actual.split() == expected.split()

    def lines(text):
        return [s.rstrip() for s in text.rstrip().splitlines()]
    return lines(actual) == lines(expected)


class Provider(Protocol):
    async def languages(self) -> dict: ...
    async def submit(self, job: dict, language_id: int) -> str: ...
    async def poll(self, job: dict) -> dict | None: ...


class MockJudgeProvider:
    """Development fixture. No submitted program is evaluated."""
    async def languages(self):
        return {k: {"id": i, "name": "Mock " + v["name"]} for i, (k, v) in enumerate(LANGUAGES.items())}

    async def submit(self, job, language_id):
        return "fixture"

    async def poll(self, job):
        accepted = "MOCK_ACCEPT" in job["source"] or (
            "MOCK_PARTIAL" in job["source"] and job["position"] == 0)
        return dict(verdict="Accepted" if accepted else "Wrong Answer", mock=True)


def encode(text):
    return base64.b64encode(text.encode()).decode()


def decode(value):
    return base64.b64decode(value or "").decode(errors="replace")


class Judge0Provider:
    async def request(self, method, path, **kwargs):
        import httpx
        url = os.environ["JUDGE0_URL"].rstrip("/")
        if not url.startswith("https://"):
            raise ValueError("HTTPS required")
        headers = {}
        if os.getenv("JUDGE0_KEY"):
            headers[os.getenv("JUDGE0_HEADER", "X-Auth-Token")] = os.environ["JUDGE0_KEY"]
        if os.getenv("JUDGE0_HOST"):
            headers["X-RapidAPI-Host"] = os.environ["JUDGE0_HOST"]
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.request(method, url + path, headers=headers, **kwargs)
            response.raise_for_status()
            return response.json()

    async def languages(self):
        return discover(await self.request("GET", "/languages"))

    async def submit(self, job, language_id):
        body = dict(language_id=language_id, source_code=encode(job["source"]), stdin=encode(job["stdin"]),
                    enable_network=False, cpu_time_limit=job["seconds"], wall_time_limit=job["seconds"]*2 + 1,
                    memory_limit=job["memory"]*1024, max_file_size=1024)
        # Only enable standard switches on a gateway known to allow compiler options.
        if os.getenv("JUDGE0_STANDARD_FLAGS") == "1" and job["language"] in ("cpp", "c"):
            body["compiler_options"] = "-std=c++17" if job["language"] == "cpp" else "-std=c17"
        data = await self.request("POST", "/submissions?base64_encoded=true&wait=false", json=body)
        return data["token"]

    async def poll(self, job):
        token = job["token"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", token):
            raise ValueError("Invalid token")
        data = await self.request("GET", f"/submissions/{token}?base64_encoded=true")
        status = data["status"]["id"]
        if status in (1, 2):
            return None
        output = decode(data.get("stdout"))
        message = " ".join([decode(data.get(field))[:2048] for field in ("stderr", "compile_output")] +
                           [str(data.get("message") or "")])
        if status == 3:
            verdict = "Accepted" if matches(output, job["expected"], job["comparison"]) else "Wrong Answer"
        elif status in range(7, 13) or status == 14:
            verdict = "Memory Limit Exceeded" if re.search(
                "memory|bad_alloc|heap space", message, re.I) or (data.get("memory") or 0) >= job["memory"]*1024 else "Runtime Error"
        else:
            verdict = {4: "Wrong Answer", 5: "Time Limit Exceeded", 6: "Compilation Error"}.get(status, ERROR)
        return dict(verdict=verdict, time=data.get("time"), memory=data.get("memory"),
                    output=output[:2048], message=message[:4096])


def provider() -> Provider:
    if local() and os.getenv("JUDGE_PROVIDER", "mock") == "mock":
        return MockJudgeProvider()
    return Judge0Provider()


def reviewed_java_enabled():
    return os.getenv("JAVA_REVIEW_ENABLED") == "1" and worker_mode() and not local() and not managed_java()


def managed_java():
    return worker_mode() and os.getenv("WORKER_JAVA_PROVIDER") == "judge0"


def worker_mode() -> bool:
    return os.getenv("JUDGE_PROVIDER") == "worker"
