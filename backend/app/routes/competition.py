import csv
from zipfile import ZipFile
import io
import json
from fastapi import APIRouter, Depends, Query, Response

from app.db import limit, local, require, transaction, uid
from app.judging import domjudge, worker
from app.judging.providers import LANGUAGES, MockJudgeProvider, provider, reviewed_java_enabled, worker_mode, managed_java
from app.judging.queue import enqueue, review_java, submit
from app.schemas import Reply, Answer, JavaReview, Join, Notice, Problem, Question, Submission, Team
from app.security import event, identity
from app.services import management

router = APIRouter()
contest = APIRouter(prefix="/competitions/{cid}")


@router.get("/me", tags=["Profiles"])
def me(user=Depends(identity)):
    enabled = None
    if worker_mode():
        with transaction() as db:
            enabled = list(worker.languages(db, require_online=False))
        if managed_java():
            enabled = [lang for lang in enabled if lang != "java"] + ["java"]
    return {**user, "languages": LANGUAGES, "demo": local(), "mock": isinstance(provider(), MockJudgeProvider),
            "domjudge": domjudge.enabled(), "reviewed_java": reviewed_java_enabled(), "worker_mode": worker_mode(), "worker_languages": enabled}


@router.get("/competitions", tags=["Competitions"])
def competitions(user=Depends(identity)):
    with transaction() as db:
        return db.rows("""select id,name,state from competitions where organization_id=? and
           (state!='draft' or ?=1 or id in (select competition_id from competition_staff where user_id=?))
           order by created_at desc,id""", user["organization_id"], user["admin"], user["id"])


@contest.get("", tags=["Competitions"])
def dashboard(compact: bool = False, e=Depends(event)):
    return management.dashboard(e, compact)


@contest.post("/teams", tags=["Teams"])
def register(data: Team, e=Depends(event)):
    limit(e.db, "registration:" + e.user["id"])
    return e.register(data)


@contest.post("/teams/join", tags=["Teams"])
def join(data: Join, e=Depends(event)):
    require(not e.staff)
    return e.register(data)


@contest.get("/problems/{pid}/tests", tags=["Problems"])
def private_tests(pid: str, e=Depends(event)):
    rows = e.problems(private=True, pid=pid)
    require(rows, "Problem not found", 404)
    return rows[0]


@contest.post("/problems", tags=["Problems"])
def add(data: Problem, e=Depends(event)):
    saved = management.save_problem(e, data)
    return {**saved, "setup": management.setup_snapshot(e)}


@contest.put("/problems/{pid}", tags=["Problems"])
def edit(pid: str, data: Problem, e=Depends(event)):
    saved = management.save_problem(e, data, pid)
    snapshot = management.setup_snapshot(e)
    # Editing invalidates previous reference runs.
    snapshot.update(history=management.history(e), pending=e.pending())
    return {**saved, "setup": snapshot}


@contest.delete("/problems/{pid}", tags=["Problems"])
def delete(pid: str, e=Depends(event)):
    management.delete_problem(e, pid)


@contest.post("/order", tags=["Problems"])
def order(ids: list[str], e=Depends(event)):
    management.draft(e)
    require(sorted(ids) == sorted(p["id"] for p in e.problems()), "Problem list changed", 409)
    for i, pid in enumerate(ids):
        e.db.execute("update problems set position=? where id=?", (i, pid))
    e.audit("reorder")


@contest.post("/submissions", status_code=202, tags=["Submissions"])
def send(data: Submission, e=Depends(event)):
    return submit(e, data)


@contest.get("/submissions", tags=["Submissions"])
def history(offset: int=Query(0, ge=0), size: int=Query(30, ge=1, le=100), e=Depends(event)):
    return management.history(e, offset, size)


@contest.get("/submissions/{sid}", tags=["Submissions"])
def inspect(sid: str, e=Depends(event)):
    s = e.db.need("select * from submissions where competition_id=? and id=?", e.id, sid)
    require(not e.needs_agreement())
    require(e.admin or (s["team_id"] and (e.staff or (e.team and s["team_id"] == e.team["id"]))))
    data = {"source": s["source"], "verdict": s["verdict"]}
    if e.admin and s["language"] == "java" and s["verdict"] == "Pending":
        data["java_review"] = True
    if e.staff:
        data["results"] = [{**r, "details": json.loads(r["details"])} for r in e.db.rows("""select t.position,t.stdin,
            t.expected,r.details,r.attempt from submission_test_results r join test_cases t on t.id=r.case_id
            where r.submission_id=? order by r.attempt desc,t.position""", sid)]
    return data


@contest.post("/submissions/{sid}/java-review", tags=["Submissions"])
def approve_java(sid: str, data: JavaReview, e=Depends(event)):
    review_java(e, sid, data.decision)


@contest.post("/submissions/{sid}/rejudge", tags=["Submissions"])
def rejudge(sid: str, e=Depends(event)):
    require(e.staff and e.state not in ("finished", "published", "archived"))
    limit(e.db, "rejudge:" + e.user["id"], 30)
    s = e.db.need("select * from submissions where id=? and competition_id=?", sid, e.id)
    require(e.admin or s["team_id"])
    if s["language"] == "java":
        require(s["verdict"] not in ("Pending", "Rejected"), "Review required", 409)
        if worker_mode() and not local() and not managed_java():
            require(reviewed_java_enabled() and e.db.get(
                "select 1 from audit_logs where competition_id=? and action='java_approve' and target=?", e.id, sid),
                "Reviewed Java approval required", 409)
    enqueue(e, sid, s["problem_id"], s["attempt"] + 1)
    e.audit("rejudge", sid)


@contest.post("/announcements", tags=["Communication"])
def notice(data: Notice, e=Depends(event)):
    require(e.staff)
    limit(e.db, "notice:" + e.user["id"])
    e.db.insert("announcements", id=uid(), competition_id=e.id, author=e.user["id"], message=data.message, sent=e.time)
    e.audit("announcement")


@contest.post("/clarifications", tags=["Communication"])
def ask(data: Question, e=Depends(event)):
    require(e.staff or e.team)
    require(not data.problem_id or any(p["id"] == data.problem_id for p in e.visible()))
    limit(e.db, "ask:" + e.user["id"])
    e.db.insert("clarification_requests", id=uid(), competition_id=e.id, team_id=None if e.staff else e.team["id"],
                author=e.user["id"], sent=e.time, updated=e.time, **data.model_dump())


@contest.put("/clarifications/{qid}", tags=["Communication"])
def answer(qid: str, data: Answer, e=Depends(event)):
    require(e.staff)
    q = e.db.need("select * from clarification_requests where id=? and competition_id=?", qid, e.id)
    require(q["team_id"] or not data.shared, "Staff reports are private", 422)
    if data.answer != q["answer"]:
        require(not e.db.get("select 1 from clarification_replies where question_id=? and parent_id=?", qid, "answer-" + qid),
                "This answer has replies. Add a follow-up instead.", 409)
    if data.shared and not q["shared"]:
        require(not e.db.get("select 1 from clarification_replies where question_id=?", qid),
                "Private replies cannot be published", 409)
    e.db.execute("update clarification_requests set answer=?,shared=?,resolved=?,updated=? where id=?",
                 (data.answer, int(data.shared), int(data.resolved), e.time, qid))
    e.audit("answer", qid)


@contest.get("/leaderboard", tags=["Leaderboard"])
def board(e=Depends(event)):
    return e.standings()


@contest.get("/leaderboard/export", tags=["Leaderboard"])
def export(e=Depends(event)):
    require(e.admin)
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["Division", "Rank", "Team", "School", "Score", "Solved", "Last gain (epoch ms)", "Attempts"])
    divisions = {d["id"]: d["name"] for d in e.divisions()}

    def safe(value):
        return "'" + value if value.lstrip().startswith(("=", "-", "+", "@")) or value.startswith(("\t", "\r", "\n")) else value

    for r in e.board():
        writer.writerow([safe(divisions[r["division_id"]]), r["rank"], safe(r["name"]), safe(r["school"]),
                         r["score"], r["solved"], r["reached"], r["attempts"]])
    return Response(file.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=results.csv"})


@router.get("/discover", tags=["Competitions"])
def discover(user=Depends(identity)):
    from app.db import now
    from app.schemas import Settings

    with transaction() as db:
        stamp = now()
        rows = db.rows("""select c.id,c.name,c.state,c.started,c.ends,s.config,
            m.team_id,f.user_id as judge from competitions c join competition_settings s on s.competition_id=c.id
            left join team_members m on m.competition_id=c.id and m.user_id=?
            left join competition_staff f on f.competition_id=c.id and f.user_id=?
            where c.organization_id=? and c.state not in ('draft','archived') order by c.created_at desc""",
            user["id"], user["id"], user["organization_id"])
        divisions = db.rows("""select d.name,d.competition_id,d.eligibility,d.restricted from divisions d
            join competitions c on c.id=d.competition_id where c.organization_id=? and c.state not in ('draft','archived')""",
            user["organization_id"])
        for row in rows:
            c = Settings.model_validate_json(row.pop("config"))
            judge = row.pop("judge")
            if row["state"] == "registration" and c.closes and stamp >= c.closes:
                row["state"] = "ready"
            if row["state"] == "ready" and c.start and stamp >= c.start:
                row.update(state="live", ends=c.start + c.duration*60000)
            if row["state"] == "live" and stamp >= row["ends"]:
                row["state"] = "finished"
            row.update(description=c.description, start=row["started"] or c.start, opens=c.opens, closes=c.closes,
                       available=bool(c.self_register and row["state"] == "registration" and stamp >= c.opens
                                      and not (judge or user["admin"] or row["team_id"])),
                       divisions=[d for d in divisions if d["competition_id"] == row["id"]])
        return rows


@contest.get("/spectator")
def spectator(e=Depends(event)):
    require(e.state != "draft")
    return dict(id=e.id, name=e.row["name"], state=e.state, now=e.time, started=e.row["started"],
                ends=e.row["ends"], frozen=bool(e.row["frozen"]), divisions=e.divisions(),
                config=dict(hide_board=e.cfg.hide_board, tiebreak=e.cfg.tiebreak, start=e.cfg.start),
                board=[{k:v for k,v in r.items() if k != "parts"} for r in e.standings(spectator=True)],
                notices=e.db.rows("select message,sent from announcements where competition_id=? order by sent desc", e.id))


@contest.get("/preview/{team}")
def preview(team: str, e=Depends(event)):
    require(e.admin)
    e.team = e.db.need("select * from teams where competition_id=? and id=?", e.id, team)
    e.admin = e.staff = False
    e._agreed = True  # Preview the post-acknowledgment screen.
    data = management.dashboard(e)
    data["team"].pop("invite", None)
    data.pop("members", None)
    data["preview"] = True
    return data


@contest.get("/problems/{pid}/domjudge.zip")
def export_domjudge_problem(pid: str, e=Depends(event)):
    require(e.admin)
    rows = e.problems(private=True, pid=pid)
    require(rows, "Problem not found", 404)
    problem = rows[0]
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("problem.yaml", json.dumps({"name": problem["title"]}))
        archive.writestr("domjudge-problem.ini", f'timelimit = {problem.get("seconds") or e.cfg.seconds}\n')
        for category, key in (("sample", "examples"), ("secret", "tests")):
            for index, case in enumerate(problem.get(key, []), 1):
                stem = f"data/{category}/{index:03d}"
                archive.writestr(stem + ".in", case["stdin"])
                archive.writestr(stem + ".ans", case["expected"])
    return Response(output.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": "attachment; filename=domjudge-problem.zip"})


@contest.get("/problems/{pid}/assets/{kind}")
def attachment(pid: str, kind: str, e=Depends(event)):
    require(any(p["id"] == pid for p in e.visible()))
    return e.db.need("select content from problem_assets where problem_id=? and kind=?", pid, kind)


@contest.post("/clarifications/{qid}/replies")
def reply(qid: str, data: Reply, e=Depends(event)):
    q = e.db.need("select * from clarification_requests where id=? and competition_id=?", qid, e.id)
    require(e.staff or (e.team and q["team_id"] == e.team["id"] and not e.needs_agreement()))
    require(data.parent_id == qid or (q["answer"] and data.parent_id == "answer-" + qid)
            or e.db.get("select 1 from clarification_replies where id=? and question_id=?", data.parent_id, qid))
    limit(e.db, "reply:" + e.user["id"])
    e.db.insert("clarification_replies", id=uid(), question_id=qid, parent_id=data.parent_id,
                author=e.user["id"], staff=int(e.staff), message=data.message, sent=e.time)
    e.db.execute("update clarification_requests set updated=?,resolved=0 where id=?", (e.time, qid))


@contest.delete("")
def delete_competition(confirm: str, e=Depends(event)):
    require(e.admin)
    require(confirm == e.id, "Confirm the selected competition", 409)
    for table in ("integrity_events", "clarification_requests", "announcements", "submissions",
                  "problems", "teams", "divisions", "audit_logs"):
        e.db.execute(f"delete from {table} where competition_id=?", (e.id,))
    e.db.execute("delete from competitions where id=?", (e.id,))
