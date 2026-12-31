"""Advisory evidence only. Browser times are bounded hints, never contest clocks."""
import logging
from contextlib import contextmanager

from app.db import limit, require, uid

SWITCH = {"leave": "tabs", "return": "tabs", "blur": "focus", "focus": "focus",
          "exit": "fullscreen", "edit": "history", "paste": "paste"}
WINDOW = 300_000


def record(e, kind, key, *, submission=None, other=None, reason=None, evidence=None):
    s = submission or {}
    e.db.execute("""insert into integrity_events
        (id,competition_id,team_id,user_id,problem_id,language,submission_id,kind,occurred,received,
         client_key,other_team,other_submission,reason,status,evidence) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
         on conflict(competition_id,team_id,user_id,client_key) do nothing""",
        (uid(), e.id, s["team_id"] if s else e.team["id"], s.get("user_id", e.user["id"]),
         s.get("problem_id"), s.get("language"), s.get("id"), kind, e.time, e.time,
         kind + ":" + key, other["team_id"] if other else None, other["id"] if other else None, reason, "open" if reason else None, evidence))


def recent(e):
    return e.db.rows("""select kind,occurred,amount,problem_id,language,client_key from integrity_events
        where competition_id=? and team_id=? and user_id=? and occurred>=?
        order by occurred desc limit 500""", e.id, e.team["id"], e.user["id"], e.time - 960_000)


@contextmanager
def advisory(db):
    # A telemetry write failure must not roll back an otherwise valid verdict or submission.
    db.execute("savepoint integrity_write")
    try:
        yield
    except Exception:
        db.execute("rollback to savepoint integrity_write")
        logging.getLogger(__name__).warning("Integrity write failed; continuing normal judging")
    finally:
        db.execute("release savepoint integrity_write")


def completed(e, sid):
    if not e.row["started"] or e.time >= e.row["ends"] + e.cfg.integrity.retention_days * 86400000:
        return
    submitted = e.db.get("""select id,team_id,user_id,problem_id,language from submissions
        where id=? and competition_id=? and team_id is not null and submitted>=?""", sid, e.id, e.row["started"])
    if submitted:
        record(e, "run", sid, submission=submitted)


def submission(e, data, sid):
    c = e.cfg.integrity
    reason = None
    if c.history:
        for row in recent(e):
            if (row["kind"] == "edit" and row["problem_id"] == data.problem_id and
                    row["language"] == data.language and row["amount"] >= c.addition and
                    e.time - row["occurred"] <= 30_000):
                reason = f'{row["amount"]} characters added within 30 seconds before submission.'
                break
    record(e, "submit", sid, reason=reason, submission=dict(id=sid, problem_id=data.problem_id,
           team_id=e.team["id"], language=data.language))


def signal(c, item, at, rows):
    def times(kind):
        return [r["occurred"] for r in rows if r["kind"] == kind and r["occurred"] <= at]

    if item.kind == "paste" and item.amount >= c.paste_chars:
        return f"Pasted {item.amount} characters (threshold {c.paste_chars})."
    if item.kind in ("leave", "exit"):
        label, threshold = ("tab departures", c.switches) if item.kind == "leave" else ("fullscreen exits", c.exits)
        count = 1 + sum(t >= at - WINDOW for t in times(item.kind))
        if count == threshold:
            return f"{count} {label} in five minutes."
    if item.kind == "edit" and item.amount >= c.addition:
        if any(r["kind"] == "submit" and r["problem_id"] == item.problem_id and
               r["language"] == item.language and 0 <= r["occurred"] - at <= 30_000 for r in rows):
            return f"{item.amount} characters added within 30 seconds before submission."
        returned = max(times("return"), default=0)
        left = max((t for t in times("leave") if t < returned), default=0)
        if left and at - returned <= 60_000 and returned - left >= c.absence_seconds * 1000:
            return f"{item.amount} characters added within a minute of returning after {(returned-left)//1000}s away."


def ingest(e, batch):
    c = e.cfg.integrity
    require(c.tracking and not e.staff and e.state == "live" and e.eligible() and not e.needs_agreement())
    limit(e.db, "activity:" + e.user["id"], 12)
    require(sum(len((x.source or "").encode()) for x in batch.events) <= 160_000, "Batch too large", 422)
    problems = {p["id"] for p in e.visible()} if any(x.problem_id for x in batch.events) else set()
    rows = recent(e) if any(x.kind in ("leave", "exit", "edit") for x in batch.events) else []
    seen = {r["client_key"] for r in rows}
    pending = []
    for item in sorted(batch.events, key=lambda x: x.at):
        key = "client:" + item.key
        require(item.kind == "open" or getattr(c, SWITCH[item.kind]), "Monitoring disabled")
        require(not item.problem_id or item.problem_id in problems, "Problem unavailable")
        if item.kind in ("edit", "paste", "open"):
            require(item.problem_id, "Problem required", 422)
        code = item.kind in ("edit", "paste")
        require((item.language in e.cfg.languages if code else item.language is None)
                and (item.amount is not None) == code, "Invalid event fields", 422)
        require((item.source is not None) == (item.kind == "edit") and
                len((item.source or "").encode()) <= 65536, "Invalid snapshot", 422)
        if key in seen:
            continue
        seen.add(key)
        at = max(e.row["started"], min(e.time, item.at))
        reason = signal(c, item, at, rows)
        rows.append(dict(kind=item.kind, occurred=at, problem_id=item.problem_id, language=item.language))
        pending.append((uid(), e.id, e.team["id"], e.user["id"], item.problem_id, item.language,
                        item.kind, at, e.time, key, item.amount, item.source, reason, "open" if reason else None))
    if pending:
        e.db.batch("""insert into integrity_events
            (id,competition_id,team_id,user_id,problem_id,language,kind,occurred,received,client_key,
             amount,evidence,reason,status) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
             on conflict(competition_id,team_id,user_id,client_key) do nothing""", pending)


def available(e):
    require(e.admin)
    require(not e.row["ends"] or e.time < e.row["ends"] + e.cfg.integrity.retention_days * 86400000,
            "Integrity retention period ended", 410)


def timeline(e, team, problem, kind, status, offset):
    available(e)
    stats = e.db.need("""select count(distinct team_id) as teams,
        count(case when status in ('open','reviewing') then 1 end) as unresolved,
        count(case when status in ('dismissed','resolved') then 1 end) as reviewed
        from integrity_events where competition_id=?""", e.id)
    stats["attention"] = e.db.need("""with flagged as (
        select team_id,other_team from integrity_events where competition_id=? and status in ('open','reviewing'))
        select count(*) as n from (select team_id from flagged union
        select other_team from flagged where other_team is not null) teams""", e.id)["n"]
    filters = ["competition_id=?"]
    args = [e.id]
    if team:
        filters.append("(team_id=? or other_team=?)")
        args.extend([team, team])
    for column, value in (("problem_id", problem), ("kind", kind), ("status", status)):
        if value:
            filters.append(column + "=?")
            args.append(value)
    items = e.db.rows("""select id,team_id,other_team,other_submission,problem_id,language,submission_id,kind,
        occurred,received,amount,reason,status,reviewed,evidence is not null as has_evidence
        from integrity_events where """ + " and ".join(filters) +
        " order by occurred desc,id limit 51 offset ?", *args, offset)
    return {"stats": stats, "items": items[:50], "more": len(items) > 50}
