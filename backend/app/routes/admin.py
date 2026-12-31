import asyncio
import os
import secrets
from fastapi import APIRouter, Depends, Header
from app.db import Error, limit, local, require, transaction, uid, now
from app.judging import domjudge, queue, worker
from app.judging.providers import provider, worker_mode, managed_java
from app.schemas import Action, Assignment, Competition, Division, Submission, WorkerClaim, WorkerResult
from app.security import event, identity
from app.services import management
from app.services.events import create

router = APIRouter(tags=["Administration"])
admin = APIRouter(prefix="/competitions/{cid}", tags=["Setup"])


@router.post("/competitions", status_code=201)
def create_competition(data: Competition, user=Depends(identity)):
    with transaction() as db:
        limit(db, "create:" + user["id"])
        if worker_mode():
            if "languages" not in data.config.model_fields_set:
                data.config.languages = ["python"]
            available = {"python"} | worker_versions(db, require_online=False).keys()
            require(set(data.config.languages) <= available, "Start a worker that supports the selected languages", 422)
        return create(db, user, data)


async def domjudge_status(event=None):
    judge = domjudge.DOMjudge()
    async with judge.client:
        return await (judge.validate(event) if event else judge.languages())


def worker_versions(db, require_online=True):
    versions = worker.languages(db, require_online=require_online and not managed_java())
    if managed_java():
        try:
            java = asyncio.run(provider().languages()).get("java")
        except Exception:
            java = None
        if java:
            versions["java"] = java
    return versions


@router.get("/judging/status")
def status(user=Depends(identity)):
    with transaction() as db:
        require(user["admin"] or db.get("select 1 from competition_staff where user_id=?", user["id"]))
        limit(db, "check:" + user["id"])
        if worker_mode():
            return worker_versions(db)
    try:
        return asyncio.run(domjudge_status() if domjudge.enabled() else provider().languages())
    except Exception:
        raise Error("Judging provider unavailable", 503)


@router.post("/judging/reconcile")
def reconcile(authorization: str = Header("")):
    require(not worker_mode() or managed_java(), "Use the WebAssembly worker endpoints", 409)
    if not local():
        _verify_worker_secret(authorization)
    if domjudge.enabled():
        try:
            return asyncio.run(queue.process())
        except (KeyError, ValueError):
            raise Error("Check DOMjudge provider settings", 503)
    return asyncio.run(queue.process())


def _verify_worker_secret(authorization: str):
    secret = os.getenv("WORKER_SECRET", "")
    require(len(secret) >= 32 and secrets.compare_digest(authorization.encode(), ("Bearer " + secret).encode()))


def _authorize_worker(authorization: str = Header("")):
    _verify_worker_secret(authorization)
    require(worker_mode(), "The WebAssembly worker is disabled", 409)


@router.post("/judging/worker/preflight", dependencies=[Depends(_authorize_worker)])
def check_worker(data: WorkerClaim):
    return worker.preflight(data.languages, data.reviewed_java)


@router.post("/judging/worker/claim", dependencies=[Depends(_authorize_worker)])
def claim_job(data: WorkerClaim | None = None):
    data = data or WorkerClaim()
    return worker.claim(data.languages, data.reviewed_java)


@router.post("/judging/worker/result", dependencies=[Depends(_authorize_worker)])
def record_job(data: WorkerResult):
    return worker.finish(data)


@admin.put("")
def configure(data: Competition, e=Depends(event)):
    require(e.admin and e.state in ("draft", "registration", "ready", "live"))
    c = data.config
    if domjudge.enabled():
        require(not c.partial, "DOMjudge mode supports full credit only", 422)
    previous = e.cfg.model_dump()
    changed = [key for key, value in c.model_dump().items() if value != previous[key]]
    if e.row["name"] != data.name:
        changed.append("name")
    if e.state != "draft":
        require(c.minimum <= c.maximum and c.rules.strip(), "Check rules and team limits", 422)
        if e.state == "live":
            require((c.start,c.opens,c.closes,c.duration,c.practice) ==
                    (e.cfg.start,e.cfg.opens,e.cfg.closes,e.cfg.duration,e.cfg.practice),
                    "Use Extend time during the live round", 409)
        else:
            require(not any((c.start,c.opens,c.closes,c.practice,c.freeze)) or
                    (0 < c.opens < c.closes <= c.start and c.start > e.time and
                     (not c.practice or c.opens <= c.practice < c.start)), "Invalid schedule", 422)
        require(all(not p.get("allowed_languages") or set(p["allowed_languages"]) & set(c.languages)
                    for p in e.problems()), "Keep a supported language for each challenge", 422)
    if worker_mode():
        worker.require_supported(c.languages)
        available = {"python", *e.cfg.languages} | worker_versions(e.db, require_online=False).keys()
        require(set(c.languages) <= available, "Start a worker that supports the selected languages", 422)
    teams = e.teams()
    require(len(teams) <= c.capacity and all(t["size"] <= c.maximum and (t["school"] or not c.require_school) for t in teams),
            "Existing teams conflict with these settings", 409)
    e.update(name=data.name)
    e.db.execute("update competition_settings set config=? where competition_id=?", (c.model_dump_json(), e.id))
    e.audit("configure", ",".join(changed))
    e.cfg = c
    if e.state != "draft":
        return None
    snapshot = management.setup_snapshot(e)
    snapshot["board"] = e.board(teams, snapshot["problems"])
    return snapshot


@admin.post("/actions")
def transition(data: Action, e=Depends(event)):
    require(e.admin)
    if data.action in ("register", "start"):
        limit(e.db, "launch:" + e.user["id"])
        if worker_mode():
            versions = worker_versions(e.db)
        else:
            try:
                versions = asyncio.run(domjudge_status(e) if domjudge.enabled() else provider().languages())
            except Error:
                raise
            except Exception:
                raise Error("Judge unavailable. Check provider settings.", 503)
        missing = set(e.cfg.languages) - versions.keys()
        require(not missing, "Judge missing languages: " + ", ".join(sorted(missing)), 422)
        e.time = now()
        e.sync()
    e.action(data)


@admin.post("/divisions")
def add_division(data: Division, e=Depends(event)):
    management.draft(e)
    e.db.insert("divisions", id=uid(), competition_id=e.id, name=data.name, eligibility=data.eligibility, restricted=int(data.restricted))
    e.audit("add division", data.name)
    return management.setup_snapshot(e)


@admin.put("/divisions/{did}")
def division(did: str, data: Division, e=Depends(event)):
    management.draft(e)
    e.db.execute("update divisions set name=?,eligibility=?,restricted=? where id=? and competition_id=?",
                 (data.name, data.eligibility, int(data.restricted), did, e.id))
    e.audit("edit division", did)
    return management.setup_snapshot(e)


@admin.delete("/divisions/{did}")
def remove_division(did: str, e=Depends(event)):
    management.draft(e)
    require(len(e.divisions()) > 1 and not e.db.get("select 1 from problem_divisions where division_id=?", did),
            "Keep one division and remove assignments first", 409)
    e.db.execute("delete from divisions where id=? and competition_id=?", (did, e.id))
    e.audit("remove division", did)
    return management.setup_snapshot(e)


@admin.put("/users/{role}")
def assign(role: str, data: Assignment, e=Depends(event)):
    require(e.admin and role in ("judge", "disabled"))
    user = e.db.need("select * from profiles where id=? and admin=0 and organization_id=?", data.user_id, e.user["organization_id"])
    if role == "judge":
        require(not e.db.get("select 1 from team_members where user_id=? and competition_id=?", user["id"], e.id))
        if data.enabled:
            e.db.insert("competition_staff", competition_id=e.id, user_id=user["id"])
        else:
            e.db.execute("delete from competition_staff where competition_id=? and user_id=?", (e.id, user["id"]))
    else:
        e.db.execute("update profiles set disabled=? where id=?", (int(data.enabled), user["id"]))
    e.audit(role + " " + str(data.enabled), user["id"])


@admin.put("/teams/{tid}/members")
def member(tid: str, data: Assignment, e=Depends(event)):
    require(e.admin)
    e.member(tid, data.user_id, data.enabled)


@admin.put("/teams/{tid}")
def approve(tid: str, approved: bool, e=Depends(event)):
    require(e.admin and e.state in ("draft", "registration", "ready"))
    e.db.execute("update teams set approved=? where id=? and competition_id=?", (int(approved), tid, e.id))
    e.audit("approval " + str(approved), tid)


@admin.post("/problems/{pid}/tests/validate")
def validate(pid: str, e=Depends(event)):
    management.draft(e)
    p = e.db.need("select * from problems where id=? and competition_id=?", pid, e.id)
    require(p["reference_source"], "Add a reference solution", 422)
    return queue.submit(e, Submission(problem_id=pid, language=p["reference_language"],
                        source=p["reference_source"], request_id=uid()), validation=True)
