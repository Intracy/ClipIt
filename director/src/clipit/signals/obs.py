"""obs-websocket v5: Szenenwechsel als Signal, Sync-Signal beim Streamstart abspielen."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import time
import uuid
from typing import Awaitable, Callable

from ..config import secret
from ..models import Signal

log = logging.getLogger(__name__)
EVENT_SCENES = 1 << 2
EVENT_OUTPUTS = 1 << 6


def auth_string(password: str, salt: str, challenge: str) -> str:
    secret_ = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret_ + challenge).encode()).digest()).decode()


class Obs:
    def __init__(self, url: str, sync_source: str):
        self.url = url
        self.sync_source = sync_source
        self.password = secret("OBS_WEBSOCKET_PASSWORD")
        self.ws = None
        self.connected = False

    async def _request(self, typ: str, data: dict | None = None) -> None:
        if self.ws:
            await self.ws.send(json.dumps({"op": 6, "d": {"requestType": typ, "requestId": uuid.uuid4().hex, "requestData": data or {}}}))

    async def play_sync(self) -> None:
        """Startet die Sync-Medienquelle neu (Blitz + Piepton in allen ISO-Szenen)."""
        await self._request("TriggerMediaInputAction", {"inputName": self.sync_source,
                                                        "mediaAction": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART"})

    async def run(self, on_signal: Callable[[Signal], Awaitable[None]], on_stream_start: Callable[[], Awaitable[None]],
                  stop: asyncio.Event, on_stream_stop: Callable[[], Awaitable[None]] | None = None) -> None:
        import websockets

        while not stop.is_set():
            try:
                async with websockets.connect(self.url) as ws:
                    self.ws = ws
                    hello = json.loads(await ws.recv())["d"]
                    ident = {"rpcVersion": 1, "eventSubscriptions": EVENT_SCENES | EVENT_OUTPUTS}
                    if "authentication" in hello:
                        a = hello["authentication"]
                        ident["authentication"] = auth_string(self.password, a["salt"], a["challenge"])
                    await ws.send(json.dumps({"op": 1, "d": ident}))
                    self.connected = True
                    while not stop.is_set():
                        msg = json.loads(await ws.recv())
                        if msg.get("op") != 5:
                            continue
                        ev = msg["d"]
                        typ, data = ev.get("eventType"), ev.get("eventData", {})
                        if typ == "CurrentProgramSceneChanged":
                            await on_signal(Signal(t=time.time(), kind="scene", note=data.get("sceneName", "")))
                        elif typ == "StreamStateChanged" and data.get("outputState") == "OBS_WEBSOCKET_OUTPUT_STARTED":
                            asyncio.create_task(on_stream_start())
                        elif typ == "StreamStateChanged" and data.get("outputState") == "OBS_WEBSOCKET_OUTPUT_STOPPED" \
                                and on_stream_stop:
                            asyncio.create_task(on_stream_stop())
            except Exception as e:  # noqa: BLE001
                log.info("OBS nicht erreichbar (%s), neuer Versuch in 10 s", e)
            finally:
                self.connected = False
                self.ws = None
            await asyncio.sleep(10)
