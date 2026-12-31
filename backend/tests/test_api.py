import pytest
from fastapi.testclient import TestClient
from demo import initialize
from main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path/"test.sqlite"
    initialize(db)
    for k, v in dict(LOCAL_DEMO="1", APP_ENV="development", DEMO_DB=str(db), VERCEL="", JUDGE_PROVIDER="mock").items():
        monkeypatch.setenv(k, v)
    with TestClient(app) as client:
        yield client


root = "/api/v1/competitions/invitational"
student = {"Authorization": "Bearer student"}


def test_auth_and_validation(client):
    assert client.get(root).status_code == 401
    assert client.post(root + "/actions", headers=student, json={"action": "end"}).status_code == 403
    assert client.post(root + "/submissions", headers=student, json={"source": "secret"}).status_code == 422
    assert client.post(root + "/teams", headers=student, json={"name": "a", "division_id": "novice", "school": "H"}).status_code == 403
    assert "tests" not in client.get(root, headers=student).json()["problems"][0]


def test_history_and_access(client):
    data = dict(source="MOCK_ACCEPT", request_id="one", problem_id="ferry", language="python")
    response = client.post(root + "/submissions", headers=student, json=data)
    assert response.status_code == 202
    assert response.json() == client.post(root + "/submissions", headers=student, json=data).json()
    url = root + "/submissions/" + response.json()["id"]
    assert client.get(url, headers={"Authorization": "Bearer rival"}).status_code == 403
    assert "results" not in client.get(url, headers=student).json()
    assert "results" in client.get(url, headers={"Authorization": "Bearer judge"}).json()
    assert client.post(url + "/rejudge", headers=student).status_code == 403


def test_host_to_export(client, monkeypatch):
    from app.db import now
    import app.judging.queue as queue

    admin = {"Authorization": "Bearer admin"}
    base = "/api/v1/competitions"
    created = client.post(base, headers=admin, json={"name": "Winter Regional"})
    assert created.status_code == 201
    path = base + "/" + created.json()["id"]
    divisions = client.get(path, headers=admin).json()["divisions"]
    stamp = now()
    config = dict(rules="Solo or team", opens=stamp-60000, closes=stamp + 60000, start=stamp + 120000)
    assert client.put(path, headers=admin, json=dict(name="Winter Regional", config=config)).is_success
    problem = dict(title="Echo", code="A", description="Repeat input", published=True,
                   divisions=[d["id"] for d in divisions], tests=[dict(stdin="hi", expected="hi")])
    pid = client.post(path + "/problems", headers=admin, json=problem).json()["id"]

    def transition(action):
        assert client.post(path + "/actions", headers=admin, json={"action": action}).is_success

    transition("register")
    team = dict(name="Otters", school="Pine", division_id=divisions[0]["id"])
    assert client.post(path + "/teams", headers=student, json=team).is_success
    assert not client.get(path, headers=student).json()["problems"]
    transition("ready")
    transition("start")
    assert client.get(path + "/problems/" + pid + "/tests", headers=student).status_code == 403
    data = dict(problem_id=pid, language="python", source="MOCK_ACCEPT", request_id="one")
    assert client.post(path + "/submissions", headers=student, json=data).status_code == 202
    assert client.post("/api/v1/judging/reconcile").json()["processed"] == 1
    monkeypatch.setattr(queue, "now", lambda: stamp + 30000)
    assert client.post("/api/v1/judging/reconcile").json()["processed"] == 1
    assert client.get(path + "/leaderboard", headers=student).json()[0]["score"] == 100
    transition("end")
    transition("publish")
    assert "Otters,Pine,100,1" in client.get(path + "/leaderboard/export", headers=admin).text


@pytest.mark.parametrize(("language", "source"), [
    ("python", "print(input())"),
    ("java", """import java.util.Scanner;
public class Main {
    public static void main(String[] args) {
        Scanner in = new Scanner(System.in);
        int passengers = in.nextInt(), spareTickets = in.nextInt();
        System.out.println(Math.max(0, passengers * 2 - spareTickets));
    }
}
"""),
])
def test_worker_claim_and_verdict(client, monkeypatch, language, source):
    from app.db import transaction

    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    monkeypatch.setenv("WORKER_SECRET", "fake-test-worker-token-with-at-least-32-characters")
    worker_headers = {"Authorization": "Bearer fake-test-worker-token-with-at-least-32-characters"}
    api = "/api/v1/judging"
    claim = api + "/worker/claim"
    result = api + "/worker/result"
    admin = {"Authorization": "Bearer admin"}
    assert client.get(api + "/status", headers=admin).status_code == 503
    assert client.post(claim, headers=student).status_code == 403
    submission = dict(problem_id="ferry", source=source, request_id="wasm-1", language=language)
    claim_request = {"languages": [language]}
    if language == "java":
        assert client.post(root + "/submissions", headers=student, json=submission).status_code == 503
    assert client.post(claim, headers=worker_headers, json=claim_request).json() is None
    assert list(client.get(api + "/status", headers=admin).json()) == [language]
    assert client.post(api + "/reconcile").status_code == 409
    if language == "java":
        invalid = dict(submission, source="public class Solution {}")
        assert client.post(root + "/submissions", headers=student, json=invalid).status_code == 422
    assert client.post(root + "/submissions", headers=student, json=dict(submission, language="cpp")).status_code == 503
    response = client.post(root + "/submissions", headers=student, json=submission)
    assert response.status_code == 202

    job = client.post(claim, headers=worker_headers, json=claim_request).json()
    assert set(job) == {"id", "lease", "language", "source", "stdin", "memory", "seconds"}
    assert job["language"] == language
    assert client.post(result, headers=student, json={}).status_code == 403
    completed = dict(job_id=job["id"], lease=job["lease"], status="ok", stdout="incorrect")
    assert client.post(result, headers=worker_headers, json=dict(completed, status="Accepted")).status_code == 422
    assert client.post(result, headers=worker_headers, json=completed).status_code == 200
    assert client.post(result, headers=worker_headers, json=completed).status_code == 409

    job = client.post(claim, headers=worker_headers, json=claim_request).json()
    with transaction() as db:
        db.execute("update judging_jobs set due=0 where id=?", (job["id"],))
    replacement = client.post(claim, headers=worker_headers, json=claim_request).json()
    assert job["id"] == replacement["id"] and job["lease"] != replacement["lease"]
    assert client.post(result, headers=worker_headers, json=dict(completed, job_id=job["id"], lease=job["lease"])).status_code == 409
    assert client.post(result, headers=worker_headers, json=dict(
        job_id=replacement["id"], lease=replacement["lease"], status="timeout")).is_success
    latest = client.get(root + "/submissions", headers=student).json()[0]
    assert latest["verdict"] in ("Wrong Answer", "Time Limit Exceeded")
    assert latest["passed"] == 0

    sid = response.json()["id"]
    assert client.post(root + "/submissions/" + sid + "/rejudge", headers=admin).is_success
    for _ in range(2):
        job = client.post(claim, headers=worker_headers, json=claim_request).json()
        # The fixture's correct answer is known to the test, never sent by /claim.
        stdout = {"15 1": "29", "1 5": "0"}[job["stdin"]]
        assert client.post(result, headers=worker_headers, json=dict(
            job_id=job["id"], lease=job["lease"], status="ok", stdout=stdout + "\n")).is_success
    assert client.get(root + "/leaderboard", headers=student).json()[0]["score"] == 100


def test_worker_claims_only_online_advertised_language(client, monkeypatch):
    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    monkeypatch.setenv("WORKER_SECRET", "fake-test-worker-token-with-at-least-32-characters")
    worker_headers = {"Authorization": "Bearer fake-test-worker-token-with-at-least-32-characters"}
    api = "/api/v1/judging"
    root = "/api/v1/competitions/invitational"
    claim = api + "/worker/claim"

    cpp = dict(problem_id="ferry", source="#include <iostream>\nint main(){std::cout << 1;}\n",
               request_id="cpp-1", language="cpp")
    assert client.post(root + "/submissions", headers=student, json=cpp).status_code == 503
    assert client.post(claim, headers=worker_headers, json={"languages": ["cpp"]}).json() is None
    assert "cpp" in client.get(api + "/status", headers={"Authorization": "Bearer admin"}).json()
    assert client.post(root + "/submissions", headers=student, json=cpp).status_code == 202
    job = client.post(claim, headers=worker_headers, json={"languages": ["python"]}).json()
    assert job is None
    job = client.post(claim, headers=worker_headers, json={"languages": ["cpp"]}).json()
    assert job["language"] == "cpp"
    assert "expected" not in job and "test" not in job
    response = client.post(api + "/worker/result", headers=worker_headers, json=dict(
        job_id=job["id"], lease=job["lease"], status="compilation error", stderr="invalid C++"))
    assert response.status_code == 200


def test_multi_language_final_standings(client, monkeypatch):
    """Simulate worker replies against the same seeded event as the browser rehearsal."""
    import csv
    import io

    secret = "synthetic-local-worker-" + "x" * 32
    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    monkeypatch.setenv("WORKER_SECRET", secret)
    worker = {"Authorization": "Bearer " + secret}
    admin = {"Authorization": "Bearer admin"}
    languages = ["java", "python", "c", "cpp"]
    api = "/api/v1/judging/worker"

    def claim():
        return client.post(api + "/claim", headers=worker, json={"languages": languages}).raise_for_status().json()

    def finish(language, correct=True):
        for _ in range(2):
            job = claim()
            assert job["language"] == language
            output = {"15 1": "29", "1 5": "0"}[job["stdin"]] if correct else "-1"
            body = dict(job_id=job["id"], lease=job["lease"], status="ok", stdout=output + "\n")
            client.post(api + "/result", headers=worker, json=body).raise_for_status()

    def action(name):
        client.post(root + "/actions", headers=admin, json={"action": name}).raise_for_status()

    def score(headers):
        rows = client.get(root + "/leaderboard", headers=headers).raise_for_status().json()
        return next(r for r in rows if r["id"] == "red")["score"]

    def submit(language, key, correct=True):
        data = dict(problem_id="ferry", language=language, source="public class Main {}", request_id=key)
        sent = client.post(root + "/submissions", headers=student, json=data)
        assert sent.status_code == 202
        finish(language, correct)
        path = root + "/submissions/" + sent.json()["id"]
        result = client.get(path, headers=student).raise_for_status().json()
        assert result["verdict"] == ("Accepted" if correct else "Wrong Answer")
        assert "results" not in result
        return path

    assert claim() is None
    submit("python", "wrong", False)
    assert score(student) == 0
    action("freeze")
    path = submit("java", "first")
    assert client.get(path, headers={"Authorization": "Bearer rival"}).status_code == 403
    assert (score(student), score(admin), score({"Authorization":"Bearer rival"})) == (100, 100, 0)
    action("unfreeze")
    for language in languages[1:]:
        path = submit(language, language)
        assert score(student) == 100
        if language == "python":
            client.post(path + "/rejudge", headers=admin).raise_for_status()
            finish(language)
            assert score(student) == 100
    action("end")
    late = dict(problem_id="ferry", language="python", source="print(-1)", request_id="after-end")
    assert client.post(root + "/submissions", headers=student, json=late).status_code == 403
    action("publish")
    assert client.post(path + "/rejudge", headers=admin).status_code == 403
    export = root + "/leaderboard/export"
    assert client.get(export, headers=student).status_code == 403
    rows = list(csv.DictReader(io.StringIO(client.get(export, headers=admin).text)))
    assert (rows[0]["Team"], rows[0]["Score"], rows[0]["Solved"], rows[0]["Rank"]) == ("Redstone Rovers", "100", "1", "1")


def test_worker_preflight_is_authenticated_and_does_not_claim(client, monkeypatch):
    from app.db import transaction
    from app.judging import worker

    path = "/api/v1/judging/worker"
    secret = "test-preflight-token-for-local-checks"
    monkeypatch.setenv("WORKER_SECRET", secret)
    headers = {"Authorization": "Bearer " + secret}
    payload = {"languages": ["python", "cpp", "c"]}
    check = path + "/preflight"
    assert client.post(check, headers=headers, json=payload).status_code == 409
    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    assert client.post(check, headers=student, json=payload).status_code == 403
    assert client.post(check, json=payload).status_code == 403
    job = dict(problem_id="ferry", source="print(0)", request_id="probe", language="python")
    assert client.post(root + "/submissions", headers=student, json=job).status_code == 202
    with transaction() as db:
        before = db.rows("select * from judging_jobs order by id")
    assert client.post(check, headers=headers, json=payload).json() == {
        "ready": True, "demo": True, "languages": ["c", "cpp", "python"]}
    with transaction() as db:
        assert db.rows("select * from judge_worker_languages") == []
        assert db.rows("select * from judging_jobs order by id") == before
    # Simulate hosted language policy while retaining the isolated SQLite connection.
    monkeypatch.setattr(worker, "local", lambda: False)
    assert client.post(check, headers=headers, json=payload).json()["demo"] is False
    for endpoint in (check, path + "/claim"):
        assert client.post(endpoint, headers=headers, json={"languages": ["java"]}).status_code == 422


def test_reviewed_java_site_queue(client, monkeypatch):
    from app.judging import providers, queue, worker
    from app.db import transaction

    # Use the hosted policy with SQLite and local synthetic identities.
    for module in (providers, queue, worker):
        monkeypatch.setattr(module, "local", lambda: False)
    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    monkeypatch.setenv("JAVA_REVIEW_ENABLED", "1")
    monkeypatch.setenv("WORKER_SECRET", "w" * 40)
    headers = {"Authorization": "Bearer " + "w" * 40}
    admin = {"Authorization": "Bearer admin"}
    judge = {"Authorization": "Bearer judge"}
    path = "/api/v1/judging/worker"
    capabilities = {"languages": ["java"], "reviewed_java": True}
    assert client.post(path + "/claim", headers=headers, json={"languages": ["java"]}).status_code == 422
    assert client.post(path + "/preflight", headers=headers, json=capabilities).is_success

    def claim():
        return client.post(path + "/claim", headers=headers, json=capabilities).raise_for_status().json()

    def send(key):
        data = dict(problem_id="ferry", request_id=key, language="java", source="public class Main {}")
        sid = client.post(root + "/submissions", headers=student, json=data).raise_for_status().json()["id"]
        return root + "/submissions/" + sid

    assert claim() is None
    approved, rejected = send("first"), send("second")
    assert claim() is None
    assert client.get(approved, headers=admin).json()["java_review"]
    assert "java_review" not in client.get(approved, headers=student).json()
    for role in (student, judge):
        assert client.post(approved + "/java-review", headers=role, json={"decision": "approve"}).status_code == 403
    assert client.post(approved + "/rejudge", headers=judge).status_code == 409
    assert client.post(rejected + "/java-review", headers=admin, json={"decision": "reject"}).is_success
    assert client.post(rejected + "/rejudge", headers=admin).status_code == 409
    assert claim() is None
    for expected in (200, 409):
        assert client.post(approved + "/java-review", headers=admin, json={"decision": "approve"}).status_code == expected
    for _ in range(2):
        job = claim()
        assert job["reviewed_java"] and "expected" not in job
        result = dict(job_id=job["id"], lease=job["lease"], status="ok", stdout={"15 1": "29", "1 5": "0"}[job["stdin"]])
        assert client.post(path + "/result", headers=headers, json=result).is_success
    assert claim() is None
    assert client.get(approved, headers=student).json()["verdict"] == "Accepted"
    assert client.post(root + "/actions", headers=admin, json={"action": "end"}).is_success
    assert client.get(root + "/leaderboard", headers=student).json()[0]["score"] == 100
    assert client.post(root + "/actions", headers=admin, json={"action": "publish"}).is_success
    with transaction() as db:
        assert db.need("select count(*) n from audit_logs where action in ('java_approve','java_reject')")["n"] == 2


@pytest.mark.parametrize("registration", ["skip", "open", "close"])
def test_manual_launch(client, registration):
    admin = {"Authorization": "Bearer admin"}
    base = "/api/v1/competitions"
    created = client.post(base, headers=admin, json={"name": "Manual event"}).json()
    path = base + "/" + created["id"]

    def action(name, headers=admin):
        return client.post(path + "/actions", headers=headers, json={"action": name})

    config = {"rules": "Team event", "duration": 45}
    settings = client.put(path, headers=admin, json={"name": "Manual", "config": config}).json()
    assert settings["checklist"]["Registration and start times"]
    assert not settings["checklist"]["Published problems in every division"]
    assert action("start").status_code == 422
    divisions = [d["id"] for d in settings["divisions"]]
    problem = dict(title="Echo", code="A", description="Repeat input", divisions=divisions,
                   published=True, practice=True, reference_source="private source",
                   tests=[dict(stdin="private input", expected="private answer")])
    saved = client.post(path + "/problems", headers=admin, json=problem).json()
    assert not all(saved["setup"]["checklist"].values())
    problem["practice"] = False
    response = client.put(path + "/problems/" + saved["id"], headers=admin, json=problem)
    assert "private" not in response.text
    assert all(response.json()["setup"]["checklist"].values())
    team = dict(name="First", school="Test", division_id=divisions[0])
    if registration != "skip":
        assert action("register").is_success
        assert client.post(path + "/teams", headers=student, json=team).is_success
        assert client.get(path, headers=student).json()["problems"] == []
        if registration == "close":
            assert action("ready").is_success
            assert client.get(path, headers=admin).json()["state"] == "ready"
    assert action("start", student).status_code == 403
    assert action("start").is_success
    live = client.get(path, headers=admin).json()
    assert live["state"] == "live"
    assert live["ends"] - live["started"] == 45 * 60000
    assert action("start").status_code == 409
    assert client.post(path + "/teams", headers=student, json=team).status_code == 403


def test_partial_schedule_is_not_manual(client):
    admin = {"Authorization": "Bearer admin"}
    base = "/api/v1/competitions"
    path = base + "/" + client.post(base, headers=admin, json={"name": "Scheduled"}).json()["id"]
    response = client.put(path, headers=admin, json={"name": "Scheduled", "config": {"opens": 100}})
    assert not response.json()["checklist"]["Registration and start times"]
    assert client.post(path + "/actions", headers=admin, json={"action": "start"}).status_code == 409


def test_live_settings_preview_spectator_and_deletion(client):
    admin = {"Authorization": "Bearer admin"}
    data = client.get(root, headers=admin).json()
    assert "student" in client.get(root, headers=student).json()["members"]
    assert client.get(root+"/preview/red", headers=student).status_code == 403
    assert client.get(root+"/preview/other", headers=admin).status_code == 404
    preview = client.get(root+"/preview/red", headers=admin).json()
    assert preview["role"] == "competitor" and "users" not in preview and "invite" not in preview["team"]
    spectator = client.get(root+"/spectator", headers=student).json()
    assert spectator["board"] and not {"history","questions","teams","users","problems"} & spectator.keys()
    compact = client.get(root+"?compact=true", headers=admin)
    assert not compact.json()["users"]
    assert len(compact.content) < len(client.get(root, headers=admin).content)
    data["config"].update(hide_board=True, rules="Revised rules", integrity={"tabs": True})
    payload = dict(name=data["name"],config=data["config"])
    assert client.put(root, headers=student, json=payload).status_code == 403
    assert client.put(root, headers=admin, json=payload).is_success
    current = client.get(root, headers=student).json()
    assert current["config"]["integrity"]["tabs"] and current["config"]["rules"] == "Revised rules"
    assert current["board"] == [] and current["mine"]["rank"] is None
    assert client.get(root+"/leaderboard", headers=student).json() == []
    assert client.get(root+"/spectator", headers=admin).json()["board"] == []
    assert client.get(root+"/preview/red", headers=admin).json()["board"] == []
    assert client.get(root+"/leaderboard", headers=admin).json()
    other = client.post("/api/v1/competitions", headers=admin,json={"name":"Keep me"}).json()["id"]
    assert client.delete(root+"?confirm=invitational",headers=student).status_code == 403
    assert client.delete(root+"?confirm=wrong",headers=admin).status_code == 409
    assert client.delete(root+"?confirm=invitational",headers=admin).is_success
    assert client.get(root,headers=admin).status_code == 404
    assert client.get("/api/v1/competitions/"+other,headers=admin).is_success
    assert client.get("/api/v1/me",headers=student).is_success


@pytest.mark.parametrize("timed", [True, False])
def test_finalization_cancels_leases(client, timed):
    from app.db import transaction, now
    from app.judging import queue
    admin = {"Authorization": "Bearer admin"}
    payload = dict(problem_id="ferry", language="python", source="MOCK_ACCEPT",request_id="lease")
    sid = client.post(root+"/submissions",headers=student,json=payload).json()["id"]
    job = queue.claim()
    if timed:
        with transaction() as db:
            db.execute("update competitions set ends=?", (now()-1,))
    else:
        assert client.post(root+"/actions", headers=admin,json={"action":"end"}).is_success
    assert not queue.finish(job, {"verdict":"Accepted"})
    assert client.post(root+"/actions", headers=admin,json={"action":"end"}).is_success
    assert client.get(root+"/submissions/"+sid,headers=student).json()["verdict"] == "Cancelled"
    assert client.post(root+"/submissions",headers=student,json=dict(payload, request_id="late")).status_code == 403
    assert queue.claim() is None
    assert client.post(root+"/actions", headers=admin,json={"action":"publish"}).is_success
    assert client.get(root,headers=student).json()["mine"]["score"] == 0


def test_registration_assets_bonus_and_replies(client):
    import base64
    from app.judging import queue
    admin = {"Authorization": "Bearer admin"}
    base = "/api/v1/competitions"
    event = client.post(base, headers=admin,json={"name":"New contest","config":{"rules":"Be fair"}}).json()["id"]
    path = base+"/"+event
    divisions = [d["id"] for d in client.get(path,headers=admin).json()["divisions"]]
    def action(name):
        return client.post(path+"/actions",headers=admin,json={"action":name}).raise_for_status()
    files = {"pdf":base64.b64encode(b"%PDF-1.4\n%%EOF").decode(),
             "png":"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}
    problem = dict(title="Read", description="Intro", constraints="Positive", published=True,
                   divisions=divisions, tests=[dict(stdin="1",expected="1")])
    assert client.post(path+"/problems",headers=admin,json=dict(problem,files={"png":"YWJj"})).status_code == 422
    pid = client.post(path+"/problems",headers=admin,json=dict(problem,files=files)).json()["id"]
    bonus = dict(problem,title="Bonus",bonus_of=pid,prize_only=True,prize="Book",allowed_languages=["python"],language_seconds={"python":4})
    bid = client.post(path+"/problems",headers=admin,json=bonus).json()["id"]
    action("register")
    assert any(d["id"]==event and d["available"] for d in client.get("/api/v1/discover",headers=student).json())
    client.post(path+"/teams",headers=student,json=dict(name="Test",school="School",division_id=divisions[0])).raise_for_status()
    action("ready")
    action("reopen")
    team = client.get(path,headers=student).json()["team"]
    partner = {"Authorization":"Bearer partner"}
    client.post(path+"/teams/join",headers=partner,json=dict(invite=team["invite"])).raise_for_status()
    assert len(client.get(path,headers=student).json()["members"])==2
    assets = path+"/problems/"+pid+"/assets/"
    assert client.get(assets+"pdf",headers=student).status_code == 403
    action("start")
    for kind, content in files.items():
        assert client.get(assets+kind,headers=student).json()["content"] == content
    payload = dict(problem_id=bid, language="c", source="MOCK_ACCEPT", request_id="bonus")
    assert client.post(path+"/submissions",headers=student,json=payload).status_code==422
    client.post(path+"/submissions",headers=student,json=dict(payload,language="python")).raise_for_status()
    job = queue.claim()
    assert job["seconds"] == 4
    assert queue.finish(job,{"verdict":"Accepted"})
    assert client.get(path,headers=student).json()["mine"]["score"]==0
    assert client.get(path,headers=admin).json()["winners"][0]["team"]=="Test"
    client.post(path+"/clarifications",headers=student,json=dict(message="Question")).raise_for_status()
    qid = client.get(path,headers=admin).json()["questions"][0]["id"]
    reply = path+"/clarifications/"+qid+"/replies"
    body = dict(message="Private",parent_id=qid)
    assert client.post(reply,headers={"Authorization":"Bearer rival"},json=body).status_code==403
    client.post(reply,headers=admin,json=body).raise_for_status()
    assert client.get(path,headers=partner).json()["questions"][0]["replies"][0]["parent_id"] == qid
    assert client.put(path+"/clarifications/"+qid,headers=admin,json=dict(answer="Public",shared=True)).status_code==409


def test_freeze_keeps_place_and_end_releases_snapshot(client):
    from app.judging import queue
    admin = {"Authorization": "Bearer admin"}
    rival = {"Authorization": "Bearer rival"}
    def board(headers):
        return client.get(root+"/leaderboard",headers=headers).json()
    before = board(student)
    assert before[1]["id"] == "red"
    client.post(root+"/actions",headers=admin,json={"action":"freeze"}).raise_for_status()
    client.post(root+"/submissions",headers=student,json=dict(problem_id="ferry",language="python",
                source="MOCK_ACCEPT", request_id="frozen")).raise_for_status()
    for _ in range(2):
        assert queue.finish(queue.claim(), {"verdict":"Accepted"})
    assert board(student)[1]["score"] == 100
    assert board(student)[1]["rank"] == 2
    assert board(rival) == before
    assert client.get(root+"/spectator",headers=admin).json()["board"][1]["score"] == 0
    assert client.get(root+"/preview/red",headers=admin).json()["mine"]["rank"] == 2
    assert board(admin)[0]["id"] == "red"
    client.post(root+"/actions",headers=admin,json={"action":"end"}).raise_for_status()
    assert board(rival)[0]["id"] == "red"
    assert not client.get(root,headers=student).json()["frozen"]


def test_domjudge_retry_poll_and_finalize(client, monkeypatch):
    import asyncio
    import base64
    import io
    import json
    from zipfile import ZipFile

    import httpx
    from app.db import transaction
    from app.judging import domjudge, queue

    admin = {"Authorization": "Bearer admin"}
    monkeypatch.setenv("JUDGE_PROVIDER", "domjudge")
    monkeypatch.setenv("DOMJUDGE_CONTESTS", '{"invitational":{"contest":"regional","team":"relay","problems":{"ferry":"tickets"}}}')
    monkeypatch.setenv("DOMJUDGE_API_URL", "https://domjudge.example/api/v4")
    monkeypatch.setenv("DOMJUDGE_USERNAME", "fixture")
    monkeypatch.setenv("DOMJUDGE_PASSWORD", "fixture")
    data = dict(problem_id="ferry", language="java", source="public class Main {}", request_id="remote")
    assert client.get(root+"/problems/ferry/domjudge.zip", headers=student).status_code == 403
    package = client.get(root+"/problems/ferry/domjudge.zip", headers=admin)
    with ZipFile(io.BytesIO(package.content)) as archive:
        assert archive.read("data/secret/001.ans").decode().strip() == "29"

    submitted = client.post(root+"/submissions", headers=student, json=data)
    assert submitted.status_code == 202
    sid = submitted.json()["id"]
    with transaction() as db:
        assert db.need("select count(*) as n from judging_jobs")["n"] == 1
    assert queue.claim() is None
    external = "aypc-" + sid + "-1"
    stored = None
    polls = 0

    def remote(request):
        nonlocal stored, polls
        base = "/api/v4/contests/regional"
        assert request.headers.get("Authorization", "").startswith("Basic ")
        if request.method == "PUT":
            assert request.url.path == base + "/submissions/" + external
            body = json.loads(request.content)
            assert body["entry_point"] == "Main"
            assert body["problem_id"] == "tickets"
            with ZipFile(io.BytesIO(base64.b64decode(body["files"][0]["data"]))) as archive:
                assert archive.read("Main.java").decode() == data["source"]
            if stored:
                return httpx.Response(400)
            stored = {k: body[k] for k in ("id", "team_id", "problem_id", "language_id")}
            raise httpx.ReadTimeout("response lost", request=request)
        if request.url.path.endswith("/submissions/"+external):
            return httpx.Response(200, json=stored)
        assert request.url.path == base + "/judgements"
        assert request.url.params["submission_id"] == external
        polls += 1
        return httpx.Response(200, json=[{"id": "7", "submission_id": external,
            "judgement_type_id": None if polls == 1 else "AC"}])

    async def drain():
        judge = domjudge.DOMjudge(httpx.MockTransport(remote))
        async with judge.client:
            for _ in range(3):
                with transaction() as db:
                    db.execute("update judging_jobs set due=0")
                assert await queue.process(judge=judge) == {"processed": 1}
    asyncio.run(drain())
    assert client.get(root+"/submissions/"+sid,headers=student).json()["verdict"] == "Accepted"
    assert client.get(root,headers=student).json()["mine"]["score"] == 100
    late = client.post(root+"/submissions", headers=student, json=dict(data, request_id="late"))
    lease = queue.claim(provider_name="domjudge")
    client.post(root+"/actions", headers=admin, json={"action":"end"}).raise_for_status()
    assert not queue.finish(lease, {"verdict":"Accepted"}, require_fresh=True)
    late_url = root+"/submissions/"+late.json()["id"]
    assert client.get(late_url, headers=student).json()["verdict"] == "Cancelled"


def test_worker_managed_java_routes_only_to_scheduler(client, monkeypatch):
    from app.db import transaction
    from app.judging import queue
    from app.judging.providers import MockJudgeProvider

    monkeypatch.setenv("JUDGE_PROVIDER", "worker")
    monkeypatch.setenv("WORKER_JAVA_PROVIDER", "judge0")
    monkeypatch.setenv("JAVA_REVIEW_ENABLED", "1")
    secret = "test-worker-secret-for-managed-java"
    monkeypatch.setenv("WORKER_SECRET", secret)
    headers = {"Authorization": "Bearer " + secret}
    api = "/api/v1/judging"
    monkeypatch.setattr(queue, "provider", MockJudgeProvider)
    assert client.post(api+"/worker/preflight", headers=headers, json={"languages":["java"]}).status_code == 422
    for language, source in [("python", "MOCK_ACCEPT"), ("java", "class Main {} // MOCK_ACCEPT")]:
        sent = client.post(root+"/submissions", headers=student, json={
            "problem_id":"ferry", "request_id":language, "language":language, "source":source})
        sent.raise_for_status()
        if language == "java":
            java_path = root+"/submissions/"+sent.json()["id"]
    assert client.get(java_path, headers=student).json()["verdict"] == "Queued"
    for _ in range(2):
        client.post(api+"/reconcile", headers=headers).raise_for_status()
        with transaction() as db:
            db.execute("update judging_jobs set due=0")
    assert client.get(java_path, headers=student).json()["verdict"] == "Accepted"
    lease = client.post(api+"/worker/claim", headers=headers, json={"languages":["python"]}).json()
    assert lease["language"] == "python"
