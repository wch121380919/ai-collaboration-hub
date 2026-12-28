"""OAuth 2.1 flow tests: register -> authorize -> token (PKCE) -> introspect."""
import base64
import hashlib

from conftest import make_task


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def test_full_oauth_flow(client, auth):
    # 1. dynamic client registration
    r = client.post("/oauth/register",
                    json={"redirect_uris": ["https://chatgpt.com/connector/oauth/cb"]})
    assert r.status_code == 201, r.text
    client_id = r.json()["client_id"]

    # 2. authorize page requires the client; approve with hub admin creds
    verifier = "verifier-" + "x" * 40
    challenge = _challenge(verifier)
    r = client.get("/oauth/authorize", params={
        "client_id": client_id,
        "redirect_uri": "https://chatgpt.com/connector/oauth/cb",
        "code_challenge": challenge, "code_challenge_method": "S256",
        "scope": "mcp", "state": "s1",
    })
    assert r.status_code == 200
    r = client.post("/oauth/authorize", data={
        "client_id": client_id,
        "redirect_uri": "https://chatgpt.com/connector/oauth/cb",
        "code_challenge": challenge, "state": "s1", "scope": "mcp",
        "username": "admin", "password": "test-pass-123", "action": "approve",
    }, follow_redirects=False)
    assert r.status_code == 302, r.text
    location = r.headers["location"]
    assert "code=" in location and "state=s1" in location
    code = location.split("code=")[1].split("&")[0]

    # 3. wrong PKCE verifier must fail
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": "https://chatgpt.com/connector/oauth/cb",
        "code_verifier": "wrong-verifier", "client_id": client_id,
    })
    assert r.status_code == 400

    # 4. correct verifier issues tokens
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": "https://chatgpt.com/connector/oauth/cb",
        "code_verifier": verifier, "client_id": client_id,
    })
    assert r.status_code == 200, r.text
    tokens = r.json()
    assert tokens["token_type"] == "Bearer"
    access = tokens["access_token"]

    # 5. code is single-use
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": "https://chatgpt.com/connector/oauth/cb",
        "code_verifier": verifier, "client_id": client_id,
    })
    assert r.status_code == 400

    # 6. introspection: active token, then refresh flow
    r = client.post("/api/oauth/introspect", data={"token": access},
                    headers={"Authorization": "Bearer mcp-tok"})
    assert r.status_code == 200 and r.json()["active"] is True
    r = client.post("/api/oauth/introspect", data={"token": "bogus"},
                    headers={"Authorization": "Bearer mcp-tok"})
    assert r.json()["active"] is False

    r = client.post("/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
        "client_id": client_id,
    })
    assert r.status_code == 200 and "access_token" in r.json()


def test_authorize_rejects_unknown_client(client):
    r = client.get("/oauth/authorize", params={
        "client_id": "nope", "redirect_uri": "https://example.com/cb",
        "code_challenge": "abc", "code_challenge_method": "S256",
    })
    assert r.status_code == 400
