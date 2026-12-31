import json
import secrets

from app.db import now, require, uid
from app.schemas import Settings
from app.services.scoring import rank


def create(db, user, data):
    require(user["admin"])
    cid = uid()
    db.insert("competitions", id=cid, name=data.name, state="draft", organization_id=user["organization_id"])
    db.insert("competition_settings", competition_id=cid, config=data.config.model_dump_json())
    for name in ("Novice", "Advanced"):
        db.insert("divisions", id=uid(), competition_id=cid, name=name, eligibility="")
    db.insert("audit_logs", id=uid(), competition_id=cid, actor=user["id"], action="create", target=cid)
    return {"id": cid}


class Event:
    def __init__(self, db, user, cid):
        self.db, self.user, self.id = db, user, cid
        self.row = db.lock("select * from competitions where id=? and organization_id=?", cid, user["organization_id"])
        require(self.row, "Competition not found", 404)
        self.admin = bool(user["admin"])
        self.staff = self.admin or bool(db.get("select 1 from competition_staff where competition_id=? and user_id=?", cid, user["id"]))
        self.team = db.get("""select t.* from teams t join team_members m on t.id=m.team_id
                              where t.competition_id=? and m.user_id=?""", cid, user["id"])
        self.cfg = Settings.model_validate_json(db.need("select config from competition_settings where competition_id=?", cid)["config"])
        self.time = now()
        require(self.staff or self.state != "draft")
        self.sync()

    @property
    def state(self):
        return self.row["state"]

    def audit(self, action, target=""):
        self.db.insert("audit_logs", id=uid(), actor=self.user["id"], competition_id=self.id, action=action, target=target)

    def update(self, **values):
        fields = ",".join(f"{key}=?" for key in values)
        self.db.execute(f"update competitions set {fields} where id=?", (*values.values(), self.id))
        self.row.update(values)

    @property
    def manual(self):
        c = self.cfg
        return not any((c.opens, c.closes, c.start, c.practice, c.freeze))

    def sync(self):
        if self.state == "finished" and self.row["frozen"] != "":
            self.finalize(self.row["ends"])
        c = self.cfg
        if self.state == "registration" and not self.manual and self.time >= c.closes:
            self.update(state="ready")
        if self.state == "ready" and not self.manual and self.time >= c.start:
            self.update(state="live", started=c.start, ends=c.start + c.duration*60000)
        if self.state == "live":
            if c.freeze and self.time >= c.freeze and self.row["frozen"] is None:
                self.update(frozen=json.dumps(self.board()))
            if self.time >= self.row["ends"]:
                self.finalize(self.row["ends"])

    def finalize(self, ended):
        self.db.execute("""update submissions set verdict='Cancelled' where competition_id=? and
            (verdict in ('Pending','Queued','Running','Compiling','Processing') or
             exists (select 1 from judging_jobs where submission_id=submissions.id))""", (self.id,))
        self.db.execute("delete from judging_jobs where submission_id in (select id from submissions where competition_id=?)", (self.id,))
        self.update(state="finished", ends=ended, frozen="")
        self.audit("finalize")

    def standings(self, actual=None, spectator=False):
        if self.staff and not spectator:
            return self.board() if actual is None else actual
        if self.cfg.hide_board:
            return []
        frozen = self.row["frozen"]
        if not frozen:
            return self.board() if actual is None else actual
        rows = json.loads(frozen)
        own = None
        if self.team and not spectator:
            current = self.board() if actual is None else actual
            own = next((r for r in current if r["id"] == self.team["id"]), None)
        for place, row in enumerate(rows, 1):
            if own and row["id"] == own["id"]:
                row.update({k: v for k, v in own.items() if k not in ("rank", "division_rank")})
            row["rank"] = place
        return rows

    def divisions(self):
        return self.db.rows("select * from divisions where competition_id=? order by name desc", self.id)

    def teams(self):
        return self.db.rows("""select t.*, (select count(*) from team_members where team_id=t.id) as size
                               from teams t where competition_id=? order by name""", self.id)

    def problems(self, private=False, pid=None):
        if private:
            require(self.admin)
        result = []
        fields = "id,body,position" + (",reference_source,reference_language" if private else "")
        query = f"select {fields} from problems where competition_id=?"
        args = [self.id]
        if pid:
            query += " and id=?"
            args.append(pid)
        for row in self.db.rows(query + " order by position,id", *args):
            p = dict(json.loads(row["body"]), id=row["id"], position=row["position"])
            if private:
                p.update(reference_source=row["reference_source"], reference_language=row["reference_language"],
                         tests=self.db.rows("select stdin,expected from test_cases where problem_id=? order by position", row["id"]))
            result.append(p)
        return result

    def eligible(self):
        return self.team and self.team["approved"] and self.db.need(
            "select count(*) as n from team_members where team_id=?", self.team["id"])["n"] >= self.cfg.minimum

    def released(self, p):
        if not p["published"]:
            return False
        if p["practice"]:
            return self.state in ("registration", "ready") and 0 < self.cfg.practice <= self.time < self.cfg.start
        return self.state in ("live", "finished", "published", "archived")

    def needs_agreement(self):
        if self.staff or not self.team or self.state != "live" or not self.cfg.integrity.agreement:
            return False
        if not hasattr(self, "_agreed"):
            self._agreed = self.db.get("""select 1 from integrity_events where competition_id=?
                and team_id=? and user_id=? and kind='agree'""", self.id, self.team["id"], self.user["id"])
        return not self._agreed

    def visible(self, problems=None):
        if problems is None:
            problems = self.problems()
        if self.staff:
            return problems
        if self.needs_agreement() or not self.eligible():
            return []
        return [p for p in problems if self.released(p) and self.team["division_id"] in p["divisions"]]

    def board(self, teams=None, problems=None):
        results = self.db.rows("""select id,team_id,problem_id,submitted,verdict,passed,total
                                 from submissions where competition_id=? and team_id is not null""", self.id)
        return rank(self.teams() if teams is None else teams,
                    self.problems() if problems is None else problems, results, self.cfg)

    def checklist(self, problems=None, divisions=None):
        c = self.cfg
        if divisions is None:
            divisions = self.divisions()
        if problems is None:
            problems = self.problems()
        problems = [p for p in problems if p["published"]]
        return {
            "Registration and start times": self.manual or 0 < c.opens < c.closes <= c.start,
            "Practice window": not c.practice or c.opens <= c.practice < c.start,
            "Freeze within contest": not c.freeze or c.start <= c.freeze < c.start + c.duration*60000,
            "Team size limits": c.minimum <= c.maximum,
            "Rules": bool(c.rules.strip()),
            "Published problems in every division": bool(divisions) and all(
                any(d["id"] in p["divisions"] and not p["practice"] and not p.get("bonus_of") for p in problems) for d in divisions),
            "Practice problems": not c.practice or any(p["practice"] for p in problems),
            "At least one enabled language per problem": all(
                not p.get("allowed_languages") or bool(set(p["allowed_languages"]) & set(c.languages)) for p in problems),
            "Unique languages": len(set(c.languages)) == len(c.languages)
        }

    def action(self, data):
        a = data.action
        require(self.admin)
        if a == "end" and self.state == "finished":
            return
        allowed = {"reopen": ["ready"], "register": ["draft"], "ready": ["registration"],
                   "start": ["draft", "registration", "ready"] if self.manual else ["ready"],
                   "end": ["live"], "extend": ["live"], "freeze": ["live"],
                   "unfreeze": ["live"], "publish": ["finished"], "archive": ["published"]}
        require(self.state in allowed[a], "Invalid competition transition", 409)
        if a in ("register", "ready", "start"):
            missing = [label for label, ok in self.checklist().items() if not ok]
            require(not missing, "Complete setup first: " + ", ".join(missing), 422)
        if a == "reopen":
            if not self.manual:
                require(self.time < self.cfg.start, "Start time has passed", 409)
                self.cfg.opens = min(self.time, self.cfg.opens)
                self.cfg.closes = self.cfg.start
                self.db.execute("update competition_settings set config=? where competition_id=?", (self.cfg.model_dump_json(), self.id))
            self.update(state="registration")
        elif a == "register":
            require(self.manual or self.time < self.cfg.closes, "Registration has already closed", 409)
            self.update(state="registration")
        elif a == "ready":
            self.update(state="ready")
        elif a == "start":
            self.update(state="live", started=self.time, ends=self.time + self.cfg.duration*60000)
        elif a == "extend":
            self.update(ends=self.row["ends"] + data.minutes*60000)
        elif a == "end":
            self.finalize(self.time)
        elif a == "freeze":
            require(not self.row["frozen"], "Already frozen", 409)
            self.update(frozen=json.dumps(self.board()))
        elif a == "unfreeze":
            self.update(frozen="")
        elif a == "publish":
            if self.pending():
                self.finalize(self.row["ends"])
            self.update(state="published", frozen="")
        else:
            self.update(state="archived")
        self.audit(a, str(data.minutes) if a == "extend" else "")

    def pending(self):
        return self.db.need("""select count(*) as n from submissions s
                               left join judging_jobs j on j.submission_id=s.id
                               where s.competition_id=? and (j.id is not null or s.verdict='Pending')""",
                            self.id)["n"]

    def register(self, data):
        c = self.cfg
        require(self.state in ("registration", "draft") if self.admin else
                not self.staff and c.self_register and self.state == "registration" and (self.manual or c.opens <= self.time < c.closes),
                "Registration is unavailable")
        require(self.admin or not self.team, "Already on a team", 409)
        if hasattr(data, "invite"):
            team = self.db.need("select * from teams where competition_id=? and invite=?", self.id, data.invite)
            tid = team["id"]
        else:
            division = self.db.need("select * from divisions where id=? and competition_id=?", data.division_id, self.id)
            require(not c.require_school or data.school.strip(), "School required", 422)
            require(len(self.teams()) < c.capacity, "No team slots left", 409)
            tid = uid()
            self.db.insert("teams", id=tid, competition_id=self.id, division_id=division["id"],
                           name=data.name, school=data.school, invite=secrets.token_urlsafe(12),
                           approved=int(self.admin or not (c.approval or division["restricted"])))
        if not self.admin:
            self.member(tid, self.user["id"], True)
        self.audit("register", tid)
        return {"id": tid}

    def member(self, tid, user_id, enabled):
        require(self.state in ("draft", "registration"))
        team = self.db.need("""select t.*,d.restricted from teams t join divisions d on t.division_id=d.id
                              where t.id=? and t.competition_id=?""", tid, self.id)
        if enabled:
            self.db.need("select id from profiles where id=? and organization_id=? and admin=0 and disabled=0",
                         user_id, self.user["organization_id"])
            require(not self.db.get("select 1 from competition_staff where user_id=? and competition_id=?", user_id, self.id))
            size = self.db.need("select count(*) as n from team_members where team_id=?", tid)["n"]
            require(size < self.cfg.maximum, "Team is full", 409)
            self.db.insert("team_members", team_id=tid, user_id=user_id, competition_id=self.id)
            if not self.admin and (self.cfg.approval or team["restricted"]):
                self.db.execute("update teams set approved=0 where id=?", (tid,))
        else:
            self.db.execute("delete from team_members where team_id=? and user_id=?", (tid, user_id))
        self.audit("add member" if enabled else "remove member", tid + " " + user_id)
