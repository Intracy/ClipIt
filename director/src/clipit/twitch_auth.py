"""Twitch-Anmeldung per Gerätecode (Device Code Grant Flow) – ohne Twitch CLI und ohne Weiterleitungsadresse.

  start()  fragt bei Twitch einen Code an; der Streamer öffnet twitch.tv/activate (auf jedem Gerät), meldet sich mit
           dem Streamer-Konto an und bestätigt den Code
  poll()   fragt nach, ob bestätigt wurde, und liefert dann den Refresh-Token (ClipIt speichert ihn in .env)
Doku: https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#device-code-grant-flow
"""
from __future__ import annotations

import time

import httpx

SCOPES = "channel:manage:broadcast user:read:chat channel:read:subscriptions bits:read"
DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"


class TwitchAuthError(RuntimeError):
    pass


class DeviceLogin:
    """Ein laufender Anmeldeversuch (der Gerätecode bleibt auf dem Server)."""

    def __init__(self, client_id: str, client_secret: str):
        if not client_id:
            raise TwitchAuthError("Erst die Client-ID der Twitch-App eintragen und speichern")
        self.client_id, self.client_secret = client_id, client_secret
        self.device_code = ""
        self.expires = 0.0
        self.interval = 5

    async def start(self, http: httpx.AsyncClient) -> dict:
        r = await http.post(DEVICE_URL, data={"client_id": self.client_id, "scopes": SCOPES})
        if r.status_code >= 400:
            raise TwitchAuthError(f"Twitch lehnt ab ({r.status_code}): {_msg(r)} – Client-ID prüfen")
        d = r.json()
        self.device_code = d["device_code"]
        self.expires = time.time() + float(d.get("expires_in", 1800))
        self.interval = int(d.get("interval", 5))
        return {"user_code": d["user_code"], "verification_uri": d["verification_uri"],
                "expires_in": int(d.get("expires_in", 1800)), "interval": self.interval}

    async def poll(self, http: httpx.AsyncClient) -> dict:
        """{"state": "pending"} oder {"state": "ok", "refresh_token", "login", "scopes"}."""
        if time.time() > self.expires:
            raise TwitchAuthError("Code abgelaufen – bitte neu starten")
        data = {"client_id": self.client_id, "scopes": SCOPES, "device_code": self.device_code,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}
        if self.client_secret:
            data["client_secret"] = self.client_secret      # vertrauliche App: Secret mitschicken
        r = await http.post(TOKEN_URL, data=data)
        if r.status_code >= 400:
            msg = _msg(r)
            if "authorization_pending" in msg or "slow_down" in msg:
                return {"state": "pending"}
            if "denied" in msg:
                raise TwitchAuthError("Anmeldung auf Twitch abgelehnt")
            raise TwitchAuthError(f"Twitch: {msg}")
        tok = r.json()
        v = await http.get(VALIDATE_URL, headers={"Authorization": f"OAuth {tok['access_token']}"})
        info = v.json() if v.status_code == 200 else {}
        return {"state": "ok", "refresh_token": tok["refresh_token"], "login": info.get("login", ""),
                "scopes": info.get("scopes") or tok.get("scope") or []}


def _msg(r: httpx.Response) -> str:
    try:
        j = r.json()
        return str(j.get("message") or j.get("error") or j)
    except ValueError:
        return r.text[:200]
