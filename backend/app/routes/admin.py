import asyncio
import os
import secrets
from fastapi import APIRouter, Depends, Header
from app.db import Error, limit, local, require, transaction, uid, now
from app.judging import queue
from app.judging.providers import provider
from app.schemas import Action, Assignment, Competition, Division, Submission
from app.security import event, identity
from app.services import management
from app.services.events import create

router = APIRouter(tags=["Administration"])
admin = APIRouter(prefix="/competitions/{cid}", tags=["Setup"])


@router.post("/competitions", status_code=201)
def create_competition(data: Competition, user=Depends(identity)):
    with transaction() as db:
        limit(db, "create:" + user["id"])
        return create(db, user, data)


@router.get("/judging/status")
def status(user=Depends(identity)):
    with transaction() as db:
        require(user["admin"] or db.get("select 1 from competition_staff where user_id=?", user["id"]))
        limit(db, "check:" + user["id"])
    try:
        return asyncio.run(provider().languages())
    except Exception:
        raise Error("Judging provider unavailable", 503)


@router.post("/judging/reconcile")
def reconcile(authorization: str = Header("")):
    secret = os.getenv("WORKER_SECRET", "")
    require(local() or (len(secret) >= 32 and secrets.compare_digest(authorization.encode(), ("Bearer " + secret).encode())))
    return asyncio.run(queue.process())


@admin.put("")
def configure(data: Competition, e=Depends(event)):
    management.draft(e)
    c = data.config
    teams = e.teams()
    require(len(teams) <= c.capacity and all(t["size"] <= c.maximum and (t["school"] or not c.require_school) for t in teams),
            "Existing teams conflict with these settings", 409)
    e.update(name=data.name)
    e.db.execute("update competition_settings set config=? where competition_id=?", (c.model_dump_json(), e.id))
    e.audit("configure")


@admin.post("/actions")
def transition(data: Action, e=Depends(event)):
    require(e.admin)
    if data.action in ("register", "start"):
        limit(e.db, "launch:" + e.user["id"])
        try:
            versions = asyncio.run(provider().languages())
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


@admin.put("/divisions/{did}")
def division(did: str, data: Division, e=Depends(event)):
    management.draft(e)
    e.db.execute("update divisions set name=?,eligibility=?,restricted=? where id=? and competition_id=?",
                 (data.name, data.eligibility, int(data.restricted), did, e.id))
    e.audit("edit division", did)


@admin.delete("/divisions/{did}")
def remove_division(did: str, e=Depends(event)):
    management.draft(e)
    require(len(e.divisions()) > 1 and not e.db.get("select 1 from problem_divisions where division_id=?", did),
            "Keep one division and remove assignments first", 409)
    e.db.execute("delete from divisions where id=? and competition_id=?", (did, e.id))
    e.audit("remove division", did)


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
