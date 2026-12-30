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
