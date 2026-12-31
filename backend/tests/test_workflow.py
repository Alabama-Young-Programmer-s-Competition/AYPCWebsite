import asyncio
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from pydantic import ValidationError
from app.db import Error, local, now, transaction, uid
from app.judging import queue
from app.judging.providers import MockJudgeProvider, discover, matches
from app.schemas import Action, Competition, Join, Problem, Settings, Submission, Team
from app.services.events import Event, create
from app.services.management import dashboard, save_problem
from app.services.scoring import ERROR, rank
from demo import initialize


def event(db, user="admin", cid="invitational"):
    return Event(db, db.need("select * from profiles where id=?", user), cid)


def send(db, source="MOCK_ACCEPT", user="student"):
    return queue.submit(event(db, user), Submission(problem_id="ferry", request_id=uid(), language="python", source=source))["id"]


def drain(judge=None, steps=2):
    for _ in range(steps):
        with transaction() as db:
            db.execute("update judging_jobs set due=0")
        asyncio.run(queue.process(judge=judge))


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = tmp.name + "/test.sqlite"
        env = patch.dict(os.environ, APP_ENV="development", LOCAL_DEMO="1", VERCEL="", DEMO_DB=path, JUDGE_PROVIDER="mock")
        env.start()
        self.addCleanup(env.stop)
        initialize(path, live=False)

    def launch(self, db):
        e = event(db)
        for a in ["register", "ready", "start"]:
            e.action(Action(action=a))
        return e

    def test_full_lifecycle_and_deadline(self):
        with transaction() as db:
            with self.assertRaises(Error):
                event(db, "student")
            with self.assertRaises(Error):
                event(db).action(Action(action="publish"))
            e = self.launch(db)
            e.action(Action(action="extend", minutes=2))
            self.assertEqual(e.row["ends"]-e.row["started"], 122*60000)
            with patch("app.services.events.now", return_value=e.row["ends"]):
                with self.assertRaises(Error):
                    send(db)
                self.assertEqual(event(db).state, "finished")
            event(db).action(Action(action="publish"))
            event(db).action(Action(action="archive"))
            self.assertEqual(event(db).state, "archived")

    def test_new_event_setup(self):
        with transaction() as db:
            admin = event(db)
            cid = create(db, admin.user, Competition(name="Spring Open", config=admin.cfg))["id"]
            e = event(db, cid=cid)
            with self.assertRaises(Error):
                e.action(Action(action="register"))
            data = admin.problems(True)[0]
            del data["position"], data["id"]
            data["divisions"] = [d["id"] for d in e.divisions()]
            save_problem(e, Problem(**data))
            e.action(Action(action="register"))
            player = event(db, "student", cid)
            player.register(Team(name="Runners", school="Test", division_id=data["divisions"][0]))
            self.assertTrue(event(db, "student", cid).eligible())

    def test_registration_and_visibility(self):
        with transaction() as db:
            event(db).action(Action(action="register"))
            e = event(db, "partner")
            self.assertFalse(e.visible())
            e.cfg.maximum = 1
            with self.assertRaises(Error):
                e.register(Join(invite="DEMO-ROVERS"))
            event(db, "partner").register(Join(invite="DEMO-ROVERS"))
            self.assertTrue(event(db, "partner").eligible())
            with self.assertRaises(Error):
                send(db)
            with self.assertRaises(Error):
                event(db, "judge").action(Action(action="ready"))
            with self.assertRaises(Error):
                event(db, "partner").register(Join(invite="DEMO-KNIGHTS"))

    def test_private_data(self):
        with transaction() as db:
            self.launch(db)
            send(db)
            for user in ["student", "rival", "judge"]:
                data = dashboard(event(db, user))
                self.assertNotIn("tests", data["problems"][0])
                self.assertNotIn("reference_source", data["problems"][0])
                self.assertNotIn("source", str(data["history"]))
                if user == "rival":
                    self.assertEqual(data["history"], [])

    def test_freeze_duplicate_and_rejudge(self):
        with transaction() as db:
            e = self.launch(db)
            e.action(Action(action="freeze"))
            ids = [send(db), send(db)]
        drain()
        with transaction() as db:
            player = dashboard(event(db, "student"))
            self.assertEqual(player["mine"]["score"], 100)
            self.assertEqual(sum(r["score"] for r in player["board"]), 100)
            self.assertEqual(event(db).board()[0]["score"], 100)
            timestamp = db.need("select submitted from submissions where id=?", ids[0])
            for sid in ids:
                queue.enqueue(event(db), sid, "ferry", 2)
        class Changed(MockJudgeProvider):
            async def poll(self, job):
                return {"verdict": "Wrong Answer"}
        drain(Changed())
        with transaction() as db:
            self.assertEqual(event(db).board()[0]["score"], 0)
            self.assertEqual(timestamp, db.need("select submitted from submissions where id=?", ids[0]))

    def test_recovery_and_failure(self):
        with transaction() as db:
            self.launch(db)
            send(db)
        stale = queue.claim()
        class Down(MockJudgeProvider):
            async def languages(self):
                raise TimeoutError
        drain(Down(), 4)
        queue.finish(stale, {"verdict": "Accepted"})
        with transaction() as db:
            self.assertEqual(db.need("select verdict from submissions")["verdict"], ERROR)
            self.assertEqual(event(db).pending(), 0)

    def test_concurrent_completion(self):
        with transaction() as db:
            self.launch(db)
            send(db)
            send(db)
        jobs = [queue.claim() for _ in range(4)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: queue.finish(j, {"verdict": "Accepted"}), jobs + jobs))
        with transaction() as db:
            self.assertEqual(event(db).board()[0]["score"], 100)
            self.assertEqual(db.need("select count(*) as n from submission_test_results")["n"], 4)

    def test_scoring(self):
        teams = [dict(id=i, approved=1, size=1, name=i, division_id="x", school="") for i in ["a", "b"]]
        problems = [dict(id="p", points=100, published=True, practice=False)]
        entries = [dict(team_id=i, id=i, problem_id="p", verdict="Wrong Answer", submitted=t, passed=1, total=2)
                   for i, t in [("a", 200), ("b", 100)]]
        board = rank(teams, problems, entries, Settings(partial=True, penalty=5))
        self.assertEqual((board[0]["id"], board[0]["score"]), ("b", 45))
        self.assertEqual(rank(teams, problems, entries, Settings())[0]["score"], 0)

    def test_input(self):
        for bad in [{"language": "ruby"}, {"source": "x"*65537}, {"admin": True}]:
            with self.assertRaises(ValidationError):
                Submission(**{**dict(language="python", problem_id="ferry", source="ok", request_id="x"), **bad})
        self.assertFalse(matches("a b", "a\nb", "lines"))
        self.assertTrue(matches("a b", "a\nb", "tokens"))
        self.assertEqual(discover([dict(name="Python (3.11)", id=909)])["python"]["id"], 909)
        with patch.dict(os.environ, VERCEL="1"):
            self.assertFalse(local())

    def test_practice_is_separate(self):
        with transaction() as db:
            admin = event(db)
            cfg = admin.cfg
            cfg.practice = now()-1000
            db.execute("update competition_settings set config=?", (cfg.model_dump_json(),))
            data = admin.problems(True)[0]
            del data["position"], data["id"]
            data.update(code="P", practice=True)
            pid = save_problem(admin, Problem(**data))["id"]
            event(db).action(Action(action="register"))
            player = event(db, "student")
            self.assertEqual([p["id"] for p in player.visible()], [pid])
            queue.submit(player, Submission(problem_id=pid, request_id=uid(), source="MOCK_ACCEPT", language="c"))
        drain()
        with transaction() as db:
            self.assertEqual(event(db).board()[0]["score"], 0)
            with patch("app.services.events.now", return_value=cfg.start):
                self.assertEqual([p["code"] for p in event(db, "student").visible()], ["A", "B"])

    def test_restricted_division_and_rate(self):
        with transaction() as db:
            db.execute("update divisions set restricted=1")
            event(db).action(Action(action="register"))
            event(db, "partner").register(Team(name="Tigers", school="Fir", division_id="novice"))
            self.assertFalse(event(db, "partner").eligible())
            event(db).action(Action(action="ready"))
            event(db).action(Action(action="start"))
            with self.assertRaises(Error):
                send(db, user="partner")
            for _ in range(10):
                send(db)
            with self.assertRaises(Error) as ctx:
                send(db)
            self.assertEqual(ctx.exception.status, 429)

    def test_reference_validation(self):
        with transaction() as db:
            admin = event(db)
            queue.submit(admin, Submission(problem_id="ferry", language="python", source="MOCK_ACCEPT",
                                          request_id=uid()), validation=True)
        drain()
        with transaction() as db:
            self.assertEqual(dashboard(event(db))["history"][0]["verdict"], "Accepted")
            self.assertEqual(dashboard(event(db, "judge"))["history"], [])
            self.assertEqual(event(db).board()[0]["score"], 0)

    def test_provider_contract(self):
        from app.judging.providers import Judge0Provider, encode

        class Fixture(Judge0Provider):
            async def request(self, method, path, **kwargs):
                if method == "POST":
                    self.sent = kwargs["json"]
                    return {"token": "test-token"}
                return {"status": {"id": 3}, "stdout": encode("42\n")}

        judge = Fixture()
        job = dict(source="placeholder", stdin="21", expected="42", comparison="lines",
                   memory=32, seconds=1, language="cpp")
        with patch.dict(os.environ, JUDGE0_STANDARD_FLAGS="1"):
            job["token"] = asyncio.run(judge.submit(job, 123))
        self.assertFalse(judge.sent["enable_network"])
        self.assertEqual(judge.sent["memory_limit"], 32768)
        self.assertEqual(judge.sent["compiler_options"], "-std=c++17")
        self.assertNotIn("expected_output", judge.sent)
        self.assertEqual(asyncio.run(judge.poll(job))["verdict"], "Accepted")
        job["comparison"] = "exact"
        self.assertEqual(asyncio.run(judge.poll(job))["verdict"], "Wrong Answer")
        available = [dict(name=label, id=i + 10) for i, label in enumerate([
            "C (GCC 12)", "Python (3.12)", "C++17 (GCC 11)", "Java (OpenJDK 17)", "JavaScript (Node 20)"])]
        self.assertEqual(set(discover(available)), {"python", "c", "cpp", "java"})

    def test_early_end_pending_and_publish(self):
        with transaction() as db:
            self.launch(db)
            send(db)
            event(db).action(Action(action="end"))
            self.assertEqual(event(db).pending(), 0)
            self.assertEqual(db.need("select verdict from submissions")["verdict"], "Cancelled")
            event(db).action(Action(action="publish"))
            with self.assertRaises(Error):
                send(db)
        drain()
        with transaction() as db:
            player = dashboard(event(db, "student"))
            self.assertEqual(player["state"], "published")
            self.assertEqual(player["board"][0]["score"], 0)
