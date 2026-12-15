import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(db):
    from ace.api.app import app
    return TestClient(app)


@pytest.mark.parametrize("path", ["/api/health", "/api/meta", "/api/overview", "/api/matches", "/api/players",
                                  "/api/tournaments", "/api/model-lab", "/api/tracker", "/api/research",
                                  "/api/data-quality"])
def test_endpoints_respond(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text[:500]


def test_player_profile_and_search(client):
    lst = client.get("/api/players", params={"tour": "atp", "q": "djokovic"}).json()
    assert lst and "Djokovic" in lst[0]["full_name"]
    prof = client.get(f"/api/players/{lst[0]['id']}").json()
    assert prof["rating_history"] and prof["recent_matches"]
    assert client.get("/api/players/999999999").status_code == 404


def test_research_ask_unrouted_is_honest(client):
    r = client.post("/api/research/ask", json={"question": "what is the capital city of france"}).json()
    assert r["answered"] is False
