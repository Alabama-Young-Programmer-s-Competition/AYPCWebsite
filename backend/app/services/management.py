import json
from app.db import require, uid


def draft(event):
    require(event.admin and event.state == "draft", "Setup is locked after registration opens")


def setup_snapshot(event):
    draft(event)
    problems = event.problems()
    divisions = event.divisions()
    return {"name": event.row["name"], "config": event.cfg.model_dump(), "problems": problems,
            "divisions": divisions, "checklist": event.checklist(problems, divisions)}


def save_problem(event, data, pid=None):
    draft(event)
    db = event.db
    require(set(data.divisions) <= {d["id"] for d in event.divisions()}, "Unknown division", 422)
    payload = data.model_dump_json(exclude={"tests", "reference_source", "reference_language"})
    if pid:
        delete_problem(event, pid, keep=True)
        db.execute("update problems set code=?,body=?,reference_source=?,reference_language=? where id=?",
                   (data.code, payload, data.reference_source, data.reference_language, pid))
    else:
        pid = uid()
        pos = db.need("select coalesce(max(position),0)+1 as n from problems where competition_id=?", event.id)["n"]
        db.insert("problems", id=pid, competition_id=event.id, code=data.code, position=pos, body=payload,
                  reference_source=data.reference_source, reference_language=data.reference_language)
    db.batch("insert into problem_divisions (problem_id,division_id) values (?,?)",
             [(pid, division) for division in set(data.divisions)])
    db.batch("insert into test_cases (id,problem_id,position,stdin,expected) values (?,?,?,?,?)",
             [(uid(), pid, i, case.stdin, case.expected) for i, case in enumerate(data.tests)])
    event.audit("save problem", pid)
    return {"id": pid}


def delete_problem(event, pid, keep=False):
    draft(event)
    db = event.db
    db.need("select id from problems where id=? and competition_id=?", pid, event.id)
    db.execute("delete from submissions where problem_id=? and team_id is null", (pid,))
    db.execute("delete from problem_divisions where problem_id=?", (pid,))
    db.execute("delete from test_cases where problem_id=?", (pid,))
    if not keep:
        db.execute("delete from problems where id=?", (pid,))
        event.audit("delete problem", pid)


def history(e, offset=0, size=30):
    query = """select s.id,s.team_id,s.problem_id,s.language,s.submitted,s.verdict,s.attempt,
                s.passed,s.total,t.name as team,p.code from submissions s
                left join teams t on t.id=s.team_id join problems p on p.id=s.problem_id where s.competition_id=?"""
    args = [e.id]
    if not e.staff:
        if e.needs_agreement() or not e.team:
            return []
        query += " and s.team_id=?"
        args.append(e.team["id"])
    elif not e.admin:
        query += " and s.team_id is not null"
    return e.db.rows(query + " order by submitted desc,s.id limit ? offset ?", *args, size, offset)


def dashboard(e):
    db = e.db
    all_problems = e.problems()
    teams = e.teams()
    divisions = e.divisions()
    problems = e.visible(all_problems)
    actual = e.board(teams, all_problems)
    frozen = e.row["frozen"]
    board = json.loads(frozen) if frozen and not e.staff else actual
    team_id = e.team and e.team["id"]
    questions = db.rows("select * from clarification_requests where competition_id=? order by updated desc", e.id)
    allowed = {p["id"] for p in problems}
    if not e.staff:
        questions = [{k: v for k, v in q.items() if k not in ("author", "team_id")} for q in questions if team_id and
                     (q["team_id"] == team_id or (q["shared"] and (not q["problem_id"] or q["problem_id"] in allowed)))]
    data = {**e.row, "frozen": bool(frozen), "config": e.cfg.model_dump(), "now": e.time,
            "role": "admin" if e.admin else "judge" if e.staff else "competitor",
            "team": e.team, "eligible": bool(e.eligible()), "divisions": divisions,
            "problems": problems, "board": board, "questions": questions,
            "mine": next((r for r in actual if r["id"] == team_id), None),
            "history": history(e), "notices": db.rows("select id,message,sent from announcements where competition_id=? order by sent desc", e.id)}
    data["needs_agreement"] = e.needs_agreement()
    if data["needs_agreement"]:
        data["questions"] = []
    if data["mine"] and frozen and not e.staff:
        data["mine"]["rank"] = next((r["rank"] for r in board if r["id"] == team_id), None)
    if e.team:
        data["attempts"] = {s["problem_id"]: s for s in db.rows("""select problem_id,count(*) as n,
          max(case when verdict='Accepted' then 1 else 0 end) as solved from submissions where team_id=? group by problem_id""", team_id)}
    if e.staff:
        data.update(pending=e.pending(), teams=teams, stats=db.rows("""select verdict,count(*) as n from submissions
          where competition_id=? and team_id is not null group by verdict""", e.id),
          active=db.need("select count(distinct team_id) as n from submissions where competition_id=?", e.id)["n"])
    if e.staff and not e.admin:
        for team in data["teams"]:
            team.pop("invite", None)
    if e.admin:
        data.update(checklist=e.checklist(all_problems, divisions), users=db.rows("""select p.id,p.email,p.disabled,p.admin,m.team_id,
            s.user_id as judge from profiles p left join team_members m on p.id=m.user_id and m.competition_id=?
            left join competition_staff s on p.id=s.user_id and s.competition_id=? where p.organization_id=? order by email""",
            e.id, e.id, e.user["organization_id"]))
    return data
