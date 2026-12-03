"""Twitch: Zuschauer-Clips, Stream-Marker, Spielkategorie und Chat/Events über EventSub (WebSocket).

Benötigte Scopes des Tokens: channel:manage:broadcast (Marker), user:read:chat (Chat),
channel:read:subscriptions, bits:read. Einrichtung: docs/06-twitch.md.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import time
from collections import Counter
from typing import Awaitable, Callable

import httpx

from ..config import secret
from ..models import Signal

log = logging.getLogger(__name__)
HELIX = "https://api.twitch.tv/helix"
EVENTSUB_WS = "wss://eventsub.wss.twitch.tv/ws"


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(s: str) -> float:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


class Twitch:
    def __init__(self, login: str):
        self.login = login
        self.client_id = secret("TWITCH_CLIENT_ID")
        self.client_secret = secret("TWITCH_CLIENT_SECRET")
        self.refresh_token = secret("TWITCH_REFRESH_TOKEN")
        self.token = ""
        self.user_id = ""
        self.http = httpx.AsyncClient(timeout=15)

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token and self.login)

    async def refresh(self) -> None:
        r = await self.http.post("https://id.twitch.tv/oauth2/token", data={
            "grant_type": "refresh_token", "refresh_token": self.refresh_token,
            "client_id": self.client_id, "client_secret": self.client_secret})
        r.raise_for_status()
        data = r.json()
        self.token = data["access_token"]
        self.refresh_token = data.get("refresh_token", self.refresh_token)

    async def _req(self, method: str, path: str, **kw) -> dict:
        if not self.token:
            await self.refresh()
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {self.token}", "Client-Id": self.client_id}
            r = await self.http.request(method, HELIX + path, headers=headers, **kw)
            if r.status_code == 401 and attempt == 0:
                await self.refresh()
                continue
            r.raise_for_status()
            return r.json() if r.content else {}
        return {}

    async def init(self) -> None:
        data = await self._req("GET", "/users", params={"login": self.login})
        self.user_id = data["data"][0]["id"]

    async def game(self) -> str:
        data = await self._req("GET", "/channels", params={"broadcaster_id": self.user_id})
        return data["data"][0].get("game_name", "") if data.get("data") else ""

    async def create_marker(self, description: str = "ClipIt") -> float | None:
        try:
            data = await self._req("POST", "/streams/markers", json={"user_id": self.user_id, "description": description[:140]})
            return float(data["data"][0]["position_seconds"])
        except (httpx.HTTPError, KeyError, IndexError) as e:
            log.warning("Stream-Marker fehlgeschlagen: %s", e)
            return None

    async def stream_started(self) -> float | None:
        """Startzeit des laufenden Twitch-Streams (für vod_offset), None wenn offline."""
        data = await self._req("GET", "/streams", params={"user_id": self.user_id})
        items = data.get("data") or []
        return _ts(items[0]["started_at"]) if items else None

    async def clips_since(self, since: float, twitch_started: float | None = None, latency_s: float = 4.0) -> list[dict]:
        """Zuschauer-Clips seit `since` mit ihrer Lage auf der Wanduhr des Mac Mini.

        Genau: `vod_offset` (Sekunden ab Twitch-Streamstart, sobald Twitch den VOD-Bezug kennt).
        Sonst geschätzt: Ein Clip endet etwa beim Erstellzeitpunkt minus Stream-Latenz.
        """
        data = await self._req("GET", "/clips", params={"broadcaster_id": self.user_id, "started_at": _iso(since), "first": 50})
        out = []
        for c in data.get("data", []):
            dur = float(c.get("duration") or 30)
            offset = c.get("vod_offset")
            if offset is not None and twitch_started:
                start, exact = twitch_started + float(offset), True
            else:
                start, exact = _ts(c["created_at"]) - latency_s - dur, False
            out.append({"id": c["id"], "start": start, "end": start + dur, "exact": exact, "title": c.get("title", ""),
                        "creator": c.get("creator_name", ""), "views": c.get("view_count", 0), "url": c.get("url", "")})
        return out

    async def eventsub(self, on_signal: Callable[[Signal], Awaitable[None]], stop: asyncio.Event, meter=None) -> None:
        """Chat (über den ChatMeter, alle paar Sekunden) und Events als Signale. Verbindet bei Abbruch neu."""
        import websockets

        bucket_s = meter.cfg.bucket_s if meter else 10.0
        while not stop.is_set():
            try:
                async with websockets.connect(EVENTSUB_WS) as ws:
                    welcome = json.loads(await ws.recv())
                    session = welcome["payload"]["session"]["id"]
                    await self._subscribe(session)
                    plain, bucket_t = Counter(), time.time()
                    while not stop.is_set():
                        wait = max(0.1, bucket_s - (time.time() - bucket_t))
                        try:
                            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=wait))
                        except asyncio.TimeoutError:
                            msg = None
                        if msg and msg["metadata"]["message_type"] == "notification":
                            sub = msg["payload"]["subscription"]["type"]
                            ev = msg["payload"]["event"]
                            if sub == "channel.chat.message":
                                if meter:
                                    m = ev.get("message") or {}
                                    emotes = [f.get("text", "") for f in m.get("fragments") or [] if f.get("type") == "emote"]
                                    meter.add(m.get("text", ""), ev.get("chatter_user_id", ""), emotes)
                                else:
                                    plain["chat"] += 1
                            else:
                                await on_signal(Signal(t=time.time(), kind="event", value=float(ev.get("bits", 0) or ev.get("viewers", 0) or 1),
                                                       note=f"{sub}: {ev.get('user_name') or ev.get('from_broadcaster_user_name', '')}"))
                        if time.time() - bucket_t >= bucket_s:
                            if meter:
                                for sig in meter.flush():
                                    await on_signal(sig)
                            else:
                                await on_signal(Signal(t=bucket_t, kind="chat_rate", value=plain["chat"] * 60 / bucket_s))
                            plain, bucket_t = Counter(), time.time()
            except Exception as e:  # noqa: BLE001 – Verbindung neu aufbauen
                log.warning("EventSub getrennt: %s", e)
                await asyncio.sleep(5)

    async def _subscribe(self, session: str) -> None:
        transport = {"method": "websocket", "session_id": session}
        b = self.user_id
        subs = [
            ("channel.chat.message", "1", {"broadcaster_user_id": b, "user_id": b}),
            ("channel.subscribe", "1", {"broadcaster_user_id": b}),
            ("channel.cheer", "1", {"broadcaster_user_id": b}),
            ("channel.raid", "1", {"to_broadcaster_user_id": b}),
        ]
        for typ, ver, cond in subs:
            try:
                await self._req("POST", "/eventsub/subscriptions", json={"type": typ, "version": ver, "condition": cond, "transport": transport})
            except httpx.HTTPError as e:
                log.warning("EventSub %s nicht abonniert: %s", typ, e)
