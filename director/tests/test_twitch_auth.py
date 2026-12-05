"""Twitch-Anmeldung per Gerätecode – gegen nachgebildete Twitch-Antworten."""
import asyncio

import httpx
import pytest

from clipit.twitch_auth import DeviceLogin, TwitchAuthError


def make(confirmed):
    def handler(req: httpx.Request):
        if req.url.path == "/oauth2/device":
            return httpx.Response(200, json={"device_code": "dev1", "user_code": "ABCD1234",
                                             "verification_uri": "https://www.twitch.tv/activate", "expires_in": 1800, "interval": 5})
        if req.url.path == "/oauth2/token":
            assert b"device_code=dev1" in req.content
            if not confirmed["v"]:
                return httpx.Response(400, json={"status": 400, "message": "authorization_pending"})
            return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "scope": ["bits:read"]})
        if req.url.path == "/oauth2/validate":
            return httpx.Response(200, json={"login": "huebi", "scopes": ["bits:read"]})
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_device_login_flow():
    confirmed = {"v": False}

    async def run():
        async with make(confirmed) as http:
            dl = DeviceLogin("cid", "secret")
            s = await dl.start(http)
            assert s["user_code"] == "ABCD1234" and "activate" in s["verification_uri"]
            assert (await dl.poll(http))["state"] == "pending"
            confirmed["v"] = True
            return await dl.poll(http)

    r = asyncio.run(run())
    assert r == {"state": "ok", "refresh_token": "rt", "login": "huebi", "scopes": ["bits:read"]}


def test_needs_client_id():
    with pytest.raises(TwitchAuthError, match="Client-ID"):
        DeviceLogin("", "x")
