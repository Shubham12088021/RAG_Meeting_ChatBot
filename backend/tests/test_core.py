from uuid import uuid4


def account(c):
    email = uuid4().hex + "@example.org"
    data = {"name": "Tester", "email": email, "password": "test-password-2026"}
    r = c.post("/api/auth/register", json=data)
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}, data


def test_auth_and_ownership(client):
    c = client
    a, credentials = account(c)
    b, _ = account(c)
    assert c.get("/api/meetings").status_code == 401
    assert c.post("/api/auth/login", json=credentials).status_code == 200
    assert (
        c.post("/api/auth/login", json={**credentials, "password": "wrong"}).status_code
        == 401
    )
    assert c.post("/api/auth/register", json=credentials).status_code == 409
    assert (
        c.post(
            "/api/meetings", headers=a, json={"title": "Design", "consent": False}
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/api/meetings",
            headers=a,
            json={
                "title": "Design",
                "consent": True,
                "meeting_url": "https://example.org",
            },
        ).status_code
        == 422
    )
    mid = c.post(
        "/api/meetings", headers=a, json={"title": "Design", "consent": True}
    ).json()["id"]
    for suffix in ("", "/summary", "/transcripts"):
        assert c.get("/api/meetings/" + mid + suffix, headers=b).status_code == 404
    assert c.get("/api/meetings", headers=b).json() == []
    assert c.delete("/api/meetings/" + mid, headers=b).status_code == 404
    assert (
        c.post(
            "/api/chat", headers=b, json={"question": "What?", "meeting_id": mid}
        ).status_code
        == 404
    )
    result = c.post(
        "/api/chat", headers=a, json={"question": "What?", "meeting_id": mid}
    ).json()
    assert result["sources"] == []
    assert c.get("/api/chat", headers=b).json() == []
    assert c.post("/api/auth/logout", headers=a).status_code == 200
    assert c.get("/api/auth/me", headers=a).status_code == 401
