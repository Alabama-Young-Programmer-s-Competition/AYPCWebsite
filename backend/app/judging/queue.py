import asyncio
import json
import os
import re

from app.db import limit, local, now, require, transaction, uid
from app.judging import domjudge
from app.judging.providers import provider, reviewed_java_enabled, worker_mode, managed_java
from app.schemas import Settings
from app.services.events import Event
from app.services import integrity
from app.services.scoring import ERROR


def enqueue(event, sid, pid, attempt):
    db = event.db
    db.execute("delete from judging_jobs where submission_id=?", (sid,))
    cases = db.rows("select id from test_cases where problem_id=? order by position", pid)
    if domjudge.enabled():
        domjudge.problem_id(event.id, pid)
        require(not event.cfg.partial and cases, "DOMjudge requires full-credit scoring and test cases", 422)
        cases = cases[:1]  # The existing case FK anchors the lease. DOMjudge runs its entire problem package.
    for case in cases:
        db.insert("judging_jobs", id=uid(), submission_id=sid, case_id=case["id"], attempt=attempt, due=now(),
                  provider="domjudge" if domjudge.enabled() else "legacy")
    db.execute("update submissions set verdict='Queued',attempt=?,passed=0 where id=?", (attempt, sid))


def submit(event, data, validation=False):
    db, user = event.db, event.user["id"]
    existing = db.get("select id from submissions where competition_id=? and user_id=? and request_id=?",
                      event.id, user, data.request_id)
    if existing:
        return existing
    if domjudge.enabled():
        require(not validation, "Validate reference submissions in DOMjudge", 409)
    if validation:
        require(event.admin and event.state == "draft")
    else:
        require(not event.staff and event.eligible() and event.state in ("registration", "ready", "live"))
    problem = next((p for p in event.visible() if p["id"] == data.problem_id), None)
    require(problem, "Problem unavailable")
    require(validation or data.language in event.cfg.languages, "Language disabled", 422)
    require(validation or not problem.get("allowed_languages") or data.language in problem["allowed_languages"], "Language restricted for this challenge", 422)
    if worker_mode() and data.language == "java":
        require(local() or reviewed_java_enabled() or managed_java(), "No Java judge is configured", 422)
    if not validation and worker_mode() and data.language != "python" and not (data.language == "java" and managed_java()):
        require(db.get("select 1 from judge_worker_languages where language=? and seen_at>=?",
                       data.language, now() - 90_000),
                "No online organizer worker currently supports this language", 503)
    require(data.source.strip() and len(data.source.encode()) <= 65536, "Source must fit in 64 KiB", 422)
    if data.language == "java":
        require(re.search(r"\bclass\s+Main\b", data.source), "Use a Main class", 422)
    team = None if validation else event.team["id"]
    limit(db, "submit:" + (team or user), 10)
    sid = uid()
    count = db.need("select count(*) as n from test_cases where problem_id=?", data.problem_id)["n"]
    db.insert("submissions", id=sid, competition_id=event.id, user_id=user, team_id=team, problem_id=data.problem_id,
              language=data.language, source=data.source, request_id=data.request_id, submitted=event.time,
              verdict="Pending", total=count)
    if not validation and event.state == "live" and event.cfg.integrity.tracking:
        with integrity.advisory(db):
            integrity.submission(event, data, sid)
    # Held Java submissions have no claimable jobs until an admin reviews the source.
    if data.language != "java" or not reviewed_java_enabled():
        enqueue(event, sid, data.problem_id, 1)
    return {"id": sid}


def review_java(event, sid, decision):
    require(event.admin)
    require(event.state not in ("finished", "published", "archived"), "Results are locked", 409)
    db = event.db
    submission = db.need("select * from submissions where id=? and competition_id=?", sid, event.id)
    require(submission["language"] == "java" and submission["verdict"] == "Pending",
            "Submission is not awaiting review", 409)
    if decision == "approve":
        require(reviewed_java_enabled(), "Reviewed Java is disabled", 409)
        enqueue(event, sid, submission["problem_id"], submission["attempt"])
    else:
        db.execute("update submissions set verdict='Rejected' where id=?", (sid,))
    event.audit("java_" + decision, sid)


def claim(languages=None, lease_ms=30000, reviewed=False, provider_name="legacy", db=None):
    if db is None:
        with transaction() as connection:
            return claim(languages, lease_ms, reviewed, provider_name, db=connection)
    sql = """select * from judging_jobs where provider=? and due<=? and submission_id in
        (select s.id from submissions s join competitions c on c.id=s.competition_id
         where c.state in ('draft','registration','ready') or (c.state='live' and c.ends>?))"""
    args = [provider_name, now(), now()]
    if languages:
        placeholders = ",".join("?" for _ in languages)
        sql += f" and submission_id in (select id from submissions where language in ({placeholders}))"
        args.extend(languages)
    if reviewed:
        # Never lease historical Java jobs from another provider without approval.
        sql += """ and exists (select 1 from submissions s where s.id=judging_jobs.submission_id
                  and (s.language!='java' or exists (select 1 from audit_logs a
                  where a.competition_id=s.competition_id and a.action='java_approve' and a.target=s.id)))"""
    sql += " order by due,id limit 1"
    row = db.get(sql if db.sqlite else sql + " for update skip locked", *args)
    if not row:
        return None
    row["lease"] = uid()
    db.execute("update judging_jobs set lease=?,due=? where id=?", (row["lease"], now() + lease_ms, row["id"]))
    info = db.need("""select s.competition_id,s.problem_id,s.submitted,s.user_id,s.language,s.source,t.stdin,t.expected,t.position,p.body,c.config
                    from submissions s join problems p on s.problem_id=p.id
                    join competition_settings c on c.competition_id=s.competition_id
                    join test_cases t on t.id=? where s.id=?""", row["case_id"], row["submission_id"])
    config, problem = Settings.model_validate_json(info.pop("config")).model_dump(), json.loads(info.pop("body"))
    return {**row, **info, "seconds": problem.get("language_seconds", {}).get(info["language"]) or problem.get("seconds") or config["seconds"],
            "memory": problem.get("memory") or config["memory"], "comparison": config["comparison"]}


def finish(job, result=None, failed=False, require_fresh=False):
    with transaction() as db:
        # Snapshot a scheduled freeze before changing any verdict.
        actor = db.need("select * from profiles where id=?", job["user_id"])
        event = Event(db, actor, job["competition_id"])
        current = db.lock("select * from judging_jobs where id=? and lease=?", job["id"], job["lease"])
        if not current or (require_fresh and current["due"] <= now()):
            return False
        sid = job["submission_id"]
        failures = job["failures"] + int(failed)
        if result is None and failures < 4 and job["polls"] < 60:
            db.execute("""update judging_jobs set lease=null,token=?,due=?,polls=polls+1,failures=? where id=?""",
                       (job["token"], now() + (2**failures)*1000, failures, job["id"]))
            db.execute("update submissions set verdict='Running' where id=?", (sid,))
            return True
        result = result or {"verdict": ERROR}
        if current["provider"] == "domjudge":
            # Aggregate verdict only. A failing submission does not report a passing-case count.
            db.execute("update submissions set verdict=?,passed=case when ?='Accepted' then total else 0 end where id=?",
                       (result["verdict"], result["verdict"], sid))
            db.execute("delete from judging_jobs where id=?", (job["id"],))
            if event.cfg.integrity.tracking and job["attempt"] == 1:
                with integrity.advisory(db):
                    integrity.completed(event, sid)
            return True
        db.insert("submission_test_results", submission_id=sid, case_id=job["case_id"], attempt=job["attempt"],
                  verdict=result["verdict"], details=json.dumps(result))
        if result["verdict"] == "Compilation Error" and job.get("language") in ("c", "cpp"):
            # All cases compile the same source with the same toolchain settings.
            db.execute("delete from judging_jobs where submission_id=? and attempt=?", (sid, job["attempt"]))
        else:
            db.execute("delete from judging_jobs where id=?", (job["id"],))
        if not db.get("select 1 from judging_jobs where submission_id=?", sid):
            verdicts = [r["verdict"] for r in db.rows("""select r.verdict from submission_test_results r
                join test_cases t on t.id=r.case_id where r.submission_id=? and r.attempt=? order by t.position""",
                sid, job["attempt"])]
            verdict = ERROR if ERROR in verdicts else next((v for v in verdicts if v != "Accepted"), "Accepted")
            if event.cfg.integrity.tracking and job["attempt"] == 1:
                with integrity.advisory(db):
                    integrity.completed(event, sid)
            db.execute("update submissions set verdict=?,passed=? where id=?", (verdict, verdicts.count("Accepted"), sid))
        return True


async def process_domjudge(size, judge):
    owns_client = judge is None
    judge = judge or domjudge.DOMjudge()

    async def run(job):
        result = None
        failed = False
        try:
            route = domjudge.routing(job["competition_id"])
            external = "aypc-" + job["submission_id"] + "-" + str(job["attempt"])
            if not job["token"]:
                await asyncio.wait_for(judge.dispatch(job, route, external), 10)
                job["token"] = external
            verdict = await asyncio.wait_for(judge.verdict(route, external), 5)
            if verdict:
                result = {"verdict": verdict}
        except Exception:
            failed = True
        finish(job, result, failed=failed, require_fresh=True)

    try:
        jobs = []
        for _ in range(size):
            job = claim(provider_name="domjudge")
            if not job:
                break
            jobs.append(job)
        await asyncio.gather(*(run(job) for job in jobs))
        return {"processed": len(jobs)}
    finally:
        if owns_client:
            await judge.client.aclose()


async def process(size=8, judge=None):
    if domjudge.enabled():
        return await process_domjudge(size, judge)
    judge = judge or provider()
    jobs = []
    for _ in range(size):
        job = claim(languages=("java",) if managed_java() else None)
        if not job:
            break
        jobs.append(job)
    languages = None
    if any(not j["token"] for j in jobs):
        try:
            languages = await asyncio.wait_for(judge.languages(), 6)
        except Exception:
            languages = {}

    async def run(job):
        result = None
        try:
            if job["token"]:
                result = await asyncio.wait_for(judge.poll(job), 7)
            else:
                language = languages[job["language"]]
                job["token"] = await asyncio.wait_for(judge.submit(job, language["id"]), 7)
                # Fast executions can report immediately, without waiting a full scheduler tick.
                if managed_java() or os.getenv("JUDGE_PROVIDER") == "judge0":
                    result = await asyncio.wait_for(judge.poll(job), 7)
        except Exception:
            finish(job, failed=True)
        else:
            finish(job, result)

    await asyncio.gather(*(run(j) for j in jobs))
    return {"processed": len(jobs)}
