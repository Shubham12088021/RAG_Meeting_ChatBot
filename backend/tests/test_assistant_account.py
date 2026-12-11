import httpx

from backend.services.assistant_profile import profile_for

from .test_core import account


def test_dedicated_account_change_is_scoped_and_keeps_old_profiles(
    local_app, monkeypatch
):
    requested = []
    monkeypatch.setattr(
        "backend.routes.live.open_setup",
        lambda owner, email: requested.append((owner, email)),
    )
    with httpx.Client(base_url=local_app + "/", trust_env=False) as client:
        owner, _ = account(client)
        other, _ = account(client)
        assert client.get("/api/bot/account", headers=owner).json() == {"email": None}
        for email in ("organizer@example.org", "minutes@example.org"):
            result = client.post("/api/bot/setup", headers=owner, json={"email": email})
            assert result.is_success, result.text
            assert (
                client.get("/api/bot/account", headers=owner).json()["email"] == email
            )
        assert client.get("/api/bot/account", headers=other).json() == {"email": None}
        assert (
            client.post(
                "/api/bot/setup", headers=owner, json={"email": "bad"}
            ).status_code
            == 422
        )
        assert profile_for(*requested[0]) != profile_for(*requested[1])
        assert profile_for(requested[0][0]) != profile_for(*requested[0])
