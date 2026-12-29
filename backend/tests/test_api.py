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
