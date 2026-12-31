import json

import pytest
from fastapi.testclient import TestClient

from app.db import now, transaction
from app.services.similarity import matches
from demo import initialize
from main import app

ROOT = "/api/v1/competitions/invitational"
URL = ROOT + "/integrity"
ADMIN = {"Authorization": "Bearer admin"}
PLAYER = {"Authorization": "Bearer student"}
RIVAL = {"Authorization": "Bearer rival"}
JUDGE = {"Authorization": "Bearer judge"}
CODE = dict(problem_id="ferry", language="python")
SUBMIT = dict(**CODE, request_id="synthetic", source="MOCK_ACCEPT")


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "integrity.sqlite"
    initialize(path)
    for key, value in dict(LOCAL_DEMO="1", APP_ENV="development", VERCEL="", DEMO_DB=str(path),
                           JUDGE_PROVIDER="mock").items():
        monkeypatch.setenv(key, value)
    with TestClient(app) as session:
        yield session


def enable(**settings):
    with transaction() as db:
        config = json.loads(db.need("select config from competition_settings")["config"])
        config["integrity"] = settings
        db.execute("update competition_settings set config=?", (json.dumps(config),))
        db.execute("update competitions set started=?", (now()-600_000,))


def item(kind, index, age=1, **fields):
    return dict(kind=kind, key=f"fixture_{index}", at=now()-age*1000, **fields)


def send(client, *items, headers=PLAYER):
    return client.post(URL + "/events", headers=headers, json={"events": items})


def timeline(client, **filters):
    result = client.get(URL, params=filters, headers=ADMIN)
    assert result.is_success, result.text
    return result.json()


def test_agreement_gates_access_and_is_individual(client):
    enable(agreement=True, history=True)
    assert not client.get(ROOT, headers=PLAYER).json()["problems"]
    assert client.post(ROOT+"/submissions", headers=PLAYER, json=SUBMIT).status_code == 403
    assert send(client, item("open", 1, problem_id="ferry")).status_code == 403
    for _ in range(2):
        assert client.post(URL+"/agreement", headers=PLAYER).is_success
    assert client.get(ROOT, headers=PLAYER).json()["problems"]
    assert client.get(ROOT, headers=RIVAL).json()["needs_agreement"]
    assert len(timeline(client)["items"]) == 1
    assert client.post(ROOT+"/submissions", headers=PLAYER, json=SUBMIT).is_success


def test_disabled_and_invalid_events(client):
    assert send(client, item("leave", 1)).status_code == 403
    enable(tabs=True)
    assert send(client, item("paste", 2, **CODE, amount=800)).status_code == 403
    assert send(client, item("open", 3, problem_id="unknown")).status_code == 403
    assert send(client, item("submit", 4)).status_code == 422
    assert send(client, item("leave", 5, team_id="blue")).status_code == 422
    assert send(client, item("blur", 6), headers=JUDGE).status_code == 403
    assert send(client, item("leave", 7, source="secret")).status_code == 422
    assert timeline(client)["items"] == []


def test_batch_replay_history_and_reviews(client):
    enable(tabs=True, paste=True, switches=2, history=True, focus=True, fullscreen=True, exits=2)
    batch = [item("leave", 1, 240), item("return", 2, 91), item("edit", 3, 89, **CODE, source="private", amount=550),
             item("blur", 4, 40), item("focus", 5, 39), item("leave", 6, 30), item("return", 7, 25),
             item("paste", 8, **CODE, amount=305), item("exit", 9, 4), item("exit", 10)]
    for _ in range(2):
        assert send(client, *batch).is_success
    data = timeline(client)
    assert len(data["items"]) == 10
    assert data["stats"] == dict(teams=1, attention=1, unresolved=4, reviewed=0)
    assert all(row["reason"] for row in data["items"] if row["status"])
    assert not timeline(client, team="blue")["items"]
    row = timeline(client, team="red", kind="edit", status="open", problem="ferry")["items"][0]
    assert "private" not in str(row)
    url = URL + "/" + row["id"]
    update = dict(status="dismissed", notes="Legitimate file upload")
    for person in [PLAYER, RIVAL, JUDGE]:
        assert client.get(URL, headers=person).status_code == 403
        assert client.get(url, headers=person).status_code == 403
        assert client.put(url, headers=person, json=update).status_code == 403
    assert client.get(url, headers=ADMIN).json()["evidence"] == "private"
    assert client.put(url, headers=ADMIN, json=update).is_success
    assert timeline(client)["stats"]["reviewed"] == 1
    assert client.get(url, headers=ADMIN).json()["notes"] == update["notes"]


def test_monitoring_does_not_change_judging(client):
    enable(history=True, manual_review=True, paste=True)
    assert send(client, item("paste", 1, amount=15, **CODE),
                item("edit", 2, source="MOCK_ACCEPT", amount=11, **CODE)).is_success
    for _ in range(2):
        assert client.post(ROOT+"/submissions", headers=PLAYER, json=SUBMIT).is_success
    assert timeline(client)["stats"]["unresolved"] == 0
    submitted = timeline(client, kind="submit")["items"]
    assert len(submitted) == 1
    url = URL + "/" + submitted[0]["id"]
    assert client.put(url, headers=ADMIN, json=dict(status="reviewing", notes="Check approach")).is_success
    for _ in range(2):
        with transaction() as db:
            db.execute("update judging_jobs set due=0")
        assert client.post("/api/v1/judging/reconcile").is_success
    assert len(timeline(client, kind="run")["items"]) == 1
    assert client.get(ROOT, headers=PLAYER).json()["mine"]["score"] == 100


def test_late_snapshot_and_retention(client):
    enable(history=True, retention_days=1)
    snapshot = item("edit", 1, **CODE, amount=600, source="x"*600)
    assert client.post(ROOT+"/submissions", headers=PLAYER, json=SUBMIT).is_success
    assert send(client, snapshot).is_success
    assert "before submission" in timeline(client, kind="edit")["items"][0]["reason"]
    with transaction() as db:
        db.execute("update competitions set ends=?", (now()-86400001,))
    assert client.get(URL, headers=ADMIN).status_code == 410


SOURCE = "\n".join(f"value{i} = total + {i} * scale;" for i in range(12))


@pytest.mark.parametrize("language", ["python", "c", "cpp", "java"])
def test_similarity_filters(language):
    comment = "#" if language == "python" else "//"
    a = dict(team_id="a", source=SOURCE, id="a", language=language)
    b = dict(a, team_id="b", id="b", source=comment + " notes\n" + SOURCE.replace(" ", "   "))
    assert len(list(matches([a, b], 90))) == 1
    assert not list(matches([a, a], 90))
    assert not list(matches([a, b], 90, SOURCE))
    assert not list(matches([dict(x, source="print(input())") for x in [a, b]], 85))


def test_post_contest_similarity(client):
    enable(similarity=True)
    for person in [PLAYER, RIVAL]:
        assert client.post(ROOT+"/submissions", headers=person, json=dict(SUBMIT, source=SOURCE)).is_success
    scan = URL+"/scan/ferry"
    assert client.post(scan, headers=ADMIN, json={}).status_code == 409
    assert client.post(ROOT+"/actions", headers=ADMIN, json={"action": "end"}).is_success
    assert client.post(scan, headers=JUDGE, json={}).status_code == 403
    for _ in range(2):
        assert client.post(scan, headers=ADMIN, json={}).json()["matches"] == 1
    assert len(timeline(client, team="blue", kind="similarity")["items"]) == 1
    assert timeline(client)["stats"]["attention"] == 2


def test_telemetry_failure_does_not_block_submission(client, monkeypatch):
    from app.services import integrity

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic failure")

    enable(manual_review=True)
    monkeypatch.setattr(integrity, "record", fail)
    assert client.post(ROOT+"/submissions", headers=PLAYER, json=SUBMIT).status_code == 202
    for _ in range(2):
        with transaction() as db:
            db.execute("update judging_jobs set due=0")
        assert client.post("/api/v1/judging/reconcile").is_success
    assert client.get(ROOT, headers=PLAYER).json()["mine"]["score"] == 100
