"""Whole-submission judging via the DOMjudge 9.0 Contest API."""
import asyncio
import base64
import io
import json
import os
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
from zipfile import ZipFile

import httpx

from app.db import require
from app.judging.providers import LANGUAGES
from app.services.scoring import ERROR

VERDICTS = {
    "AC": "Accepted", "WA": "Wrong Answer", "PE": "Wrong Answer",
    "CE": "Compilation Error", "RTE": "Runtime Error", "TLE": "Time Limit Exceeded",
    "MLE": "Memory Limit Exceeded", "OLE": "Runtime Error", "NO": "Wrong Answer",
}
FILENAMES = {"python": "main.py", "c": "main.c", "cpp": "main.cpp", "java": "Main.java"}


def enabled():
    return os.getenv("JUDGE_PROVIDER") == "domjudge"


def routing(competition_id):
    try:
        route = json.loads(os.environ["DOMJUDGE_CONTESTS"])[competition_id]
        if not route["contest"] or not route["team"] or not isinstance(route["problems"], dict):
            raise ValueError
        return route
    except (KeyError, TypeError, ValueError):
        require(False, "DOMjudge contest mapping is missing or invalid", 503)


def problem_id(competition_id, pid):
    remote = routing(competition_id)["problems"].get(pid)
    require(isinstance(remote, str) and remote.strip(), "Problem is not mapped to DOMjudge", 503)
    return remote


class DOMjudge:
    def __init__(self, transport=None):
        url = os.environ["DOMJUDGE_API_URL"].rstrip("/")
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.query or parsed.fragment):
            raise ValueError("DOMjudge requires a verified HTTPS API URL")
        self.ids = json.loads(os.getenv("DOMJUDGE_LANGUAGES") or '{"python":"python3","c":"c","cpp":"cpp","java":"java"}')
        if not isinstance(self.ids, dict) or not all(
            key in LANGUAGES and isinstance(value, str) and value for key, value in self.ids.items()
        ) or len(set(self.ids.values())) != len(self.ids):
            raise ValueError("Invalid DOMjudge language mapping")
        self.client = httpx.AsyncClient(base_url=url + "/", timeout=5,
            auth=(os.environ["DOMJUDGE_USERNAME"], os.environ["DOMJUDGE_PASSWORD"]), transport=transport)

    @staticmethod
    def path(route):
        return "contests/" + quote(str(route["contest"]), safe="")

    async def get(self, path, **kwargs):
        response = await self.client.get(path, **kwargs)
        response.raise_for_status()
        return response.json()

    async def languages(self, route=None):
        path = self.path(route) + "/languages" if route else "languages"
        available = {str(lang["id"]): lang for lang in await self.get(path)}
        return {key: available[remote] for key, remote in self.ids.items() if remote in available}

    async def validate(self, event):
        route = routing(event.id)
        match = self.path(route)
        languages = await self.languages(route)
        remote_problems, teams = await asyncio.gather(self.get(match + "/problems"), self.get(match + "/teams"))
        require(str(route["team"]) in {str(t["id"]) for t in teams}, "DOMjudge relay team is missing", 422)
        ids = {str(p["id"]) for p in remote_problems}
        published = [p for p in event.problems() if p["published"]]
        mapped = [problem_id(event.id, p["id"]) for p in published]
        require(set(mapped) <= ids, "Check DOMjudge problem mappings", 422)
        require(not event.cfg.partial and not any(p["practice"] for p in published),
                "DOMjudge mode currently supports full-credit main rounds only", 422)
        return languages

    async def dispatch(self, job, route, external):
        language = job["language"]
        with io.BytesIO() as buffer:
            with ZipFile(buffer, "w") as archive:
                archive.writestr(FILENAMES[language], job["source"])
            data = base64.b64encode(buffer.getvalue()).decode()
        path = self.path(route) + "/submissions/" + external
        payload = {
            "id": external, "team_id": str(route["team"]), "problem_id": problem_id(job["competition_id"], job["problem_id"]),
            "language_id": self.ids[language], "entry_point": "Main" if language == "java" else FILENAMES[language],
            "time": datetime.fromtimestamp(job["submitted"] / 1000, tz=timezone.utc).isoformat(),
            "files": [{"mime": "application/zip", "data": data}],
        }
        response = await self.client.put(path, json=payload)
        if response.status_code in (400, 409):
            # A retry may arrive after DOMjudge stored the submission but before AYPC received its reply.
            existing = await self.client.get(path)
            if existing.is_success:
                stored = existing.json()
                if all(str(stored.get(key)) == payload[key] for key in ("id", "team_id", "problem_id", "language_id")):
                    return
        response.raise_for_status()
        if str(response.json().get("id")) != external:
            raise ValueError("Unexpected DOMjudge submission ID")

    async def verdict(self, route, external):
        results = await self.get(self.path(route) + "/judgements", params={"submission_id": external})
        matching = [row for row in results if str(row.get("submission_id")) == external and row.get("valid") is not False]
        if not matching:
            return None
        latest = max(matching, key=lambda row: int(row["id"]))
        result = latest.get("judgement_type_id")
        return VERDICTS.get(result, ERROR) if result else None
