"""The HTTP worker receives minimal data. The API owns output comparison and scores."""
from app.db import now, require, transaction
from app.judging import queue
from app.judging.providers import matches
from app.schemas import Settings
from app.services.scoring import ERROR

HEARTBEAT_MAX_AGE = 45_000


def languages(db):
    beat = db.get("select seen_at from judge_worker_heartbeat where id=1")
    require(beat and now() - beat["seen_at"] <= HEARTBEAT_MAX_AGE,
            "Python worker offline. Start the AYPC worker on the organizer computer.", 503)
    return {"python": {"name": "Python 3 (AYPC WebAssembly worker)"}}


def claim():
    with transaction() as db:
        db.execute("""insert into judge_worker_heartbeat(id,seen_at) values (1,?)
                      on conflict(id) do update set seen_at=excluded.seen_at""", (now(),))
    job = queue.claim(python_worker=True)
    if not job:
        return None
    return {key: job[key] for key in ("id", "lease", "source", "stdin", "seconds", "memory")}


def finish(data):
    with transaction() as db:
        job = db.get("""select j.*,s.competition_id,s.user_id,t.expected,c.config
                      from judging_jobs j join submissions s on s.id=j.submission_id
                      join test_cases t on t.id=j.case_id
                      join competition_settings c on c.competition_id=s.competition_id
                      where j.id=? and j.lease=? and j.due>? and s.language='python'""",
                     data.job_id, data.lease, now())
    require(job, "The job lease is no longer active", 409)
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
