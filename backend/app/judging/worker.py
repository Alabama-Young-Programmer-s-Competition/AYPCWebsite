"""The HTTP worker receives minimal data. The API owns output comparison and scores."""
from app.db import local, now, require, transaction
from app.judging import queue
from app.judging.providers import LANGUAGES, matches, reviewed_java_enabled, managed_java
from app.schemas import Settings
from app.services.scoring import ERROR

HEARTBEAT_MAX_AGE = 90_000
WORKER_LEASE = 75_000


def require_supported(enabled):
    require(local() or "java" not in enabled or reviewed_java_enabled() or managed_java(), "Reviewed Java is disabled", 422)


def check_capabilities(enabled, reviewed):
    require(not managed_java() or "java" not in enabled, "Java is handled by Judge0", 422)
    require_supported(enabled)
    if reviewed:
        require(reviewed_java_enabled() and "java" in enabled, "Reviewed Java is disabled", 422)
    elif not local():
        require("java" not in enabled, "Java requires the reviewed CheerpJ worker", 422)


def preflight(enabled, reviewed=False):
    check_capabilities(enabled, reviewed)
    with transaction() as db:
        # Check the deployed schema without claiming a case or publishing a heartbeat.
        db.rows("select language,seen_at from judge_worker_languages where 1=0")
        db.rows("select id,lease,due,submission_id,case_id from judging_jobs where 1=0")
    return {"ready": True, "languages": sorted(set(enabled)), "demo": local()}


def languages(db, require_online=True):
    rows = db.rows("select language from judge_worker_languages where seen_at>=? order by language",
                   now() - HEARTBEAT_MAX_AGE)
    if not local() and not reviewed_java_enabled():
        rows = [row for row in rows if row["language"] != "java"]
    if require_online:
        require(rows, "Judging worker offline. Start the AYPC worker on the organizer computer.", 503)
    return {row["language"]: {"name": LANGUAGES[row["language"]]["name"] + " (AYPC WebAssembly worker)"}
            for row in rows}


def claim(enabled, reviewed=False):
    check_capabilities(enabled, reviewed)
    enabled = sorted(set(enabled))
    with transaction() as db:
        stamp = now()
        db.batch("""insert into judge_worker_languages(language,seen_at) values (?,?)
                    on conflict(language) do update set seen_at=excluded.seen_at""",
                 [(language, stamp) for language in enabled])
        job = queue.claim(languages=enabled, lease_ms=WORKER_LEASE, reviewed=reviewed, db=db)
    if not job:
        return None
    data = {key: job[key] for key in ("id", "lease", "language", "source", "stdin", "seconds", "memory")}
    if reviewed and job["language"] == "java":
        data["reviewed_java"] = True
    return data


def finish(data):
    with transaction() as db:
        job = db.get("""select j.*,s.competition_id,s.user_id,s.language,t.expected,c.config
                      from judging_jobs j join submissions s on s.id=j.submission_id
                      join test_cases t on t.id=j.case_id
                      join competition_settings c on c.competition_id=s.competition_id
                      where j.id=? and j.lease=? and j.due>?""",
                     data.job_id, data.lease, now())
    require(job and not (managed_java() and job["language"] == "java"), "The job lease is no longer active", 409)
    if data.status == "internal error":
        saved = queue.finish(job, failed=True, require_fresh=True)
    else:
        verdict = {
            "runtime error": "Runtime Error",
            "compilation error": "Compilation Error",
            "timeout": "Time Limit Exceeded",
            "memory limit": "Memory Limit Exceeded",
            "output limit": "Runtime Error",
        }.get(data.status, ERROR)
        if data.status == "ok":
            mode = Settings.model_validate_json(job["config"]).comparison
            verdict = "Accepted" if matches(data.stdout, job["expected"], mode) else "Wrong Answer"
        saved = queue.finish(job, {"verdict": verdict, "output": data.stdout[:2048],
                                   "message": data.stderr[:2048], "time": data.elapsed}, require_fresh=True)
    require(saved, "The job lease is no longer active", 409)
    return {"recorded": True}
