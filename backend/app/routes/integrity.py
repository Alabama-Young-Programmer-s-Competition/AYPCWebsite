from fastapi import APIRouter, Depends, Query
from pydantic import Field

from app.db import limit, require
from app.schemas import Batch, Model, Review
from app.security import event
from app.services import integrity, similarity

router = APIRouter(prefix="/competitions/{cid}/integrity", tags=["Integrity"])


class Scan(Model):
    starter: str = Field("", max_length=16000)


@router.post("/agreement")
def agree(e=Depends(event)):
    require(e.cfg.integrity.agreement and not e.staff and e.state == "live" and e.eligible())
    limit(e.db, "agree:" + e.user["id"])
    integrity.record(e, "agree", "v1")


@router.post("/events")
def activity(batch: Batch, e=Depends(event)):
    integrity.ingest(e, batch)


@router.get("")
def timeline(team: str = "", problem: str = "", kind: str = "", status: str = "",
             offset: int = Query(0, ge=0, le=1000000), e=Depends(event)):
    return integrity.timeline(e, team, problem, kind, status, offset)


@router.post("/scan/{pid}")
def scan(pid: str, data: Scan, e=Depends(event)):
    return similarity.scan(e, pid, data.starter)


@router.get("/{eid}")
def detail(eid: str, e=Depends(event)):
    integrity.available(e)
    return e.db.need("""select evidence,notes,reviewed,status,reason from integrity_events
        where competition_id=? and id=?""", e.id, eid)


@router.put("/{eid}")
def review(eid: str, data: Review, e=Depends(event)):
    integrity.available(e)
    row = e.db.need("select reason,kind from integrity_events where competition_id=? and id=?", e.id, eid)
    require(row["reason"] or (e.cfg.integrity.manual_review and row["kind"] == "submit"))
    require(row["reason"] or data.notes.strip(), "Explain the manual review in the notes", 422)
    e.db.execute("""update integrity_events set status=?,notes=?,reviewer=?,reviewed=?,
        reason=coalesce(reason,?) where id=? and competition_id=?""",
        (data.status, data.notes, e.user["id"], e.time, "Manual review: " + data.notes, eid, e.id))
    e.audit("integrity_" + data.status, eid)
