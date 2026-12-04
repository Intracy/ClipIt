"""HTTP-API, WebSocket und Auslieferung des Dashboards.

Schutz: PIN-Anmeldung mit signiertem Cookie. Der Mac Mini selbst (127.0.0.1, Kiosk-Fenster)
braucht keine PIN. Stream Deck und Skripte nutzen `?key=` (server.trigger_key).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import media
from ..config import Settings
from ..models import Range, Source, Status
from ..resolve import ResolveError, open_in_resolve
from ..resolve.export import export as export_for_resolve
from ..worker import Director

log = logging.getLogger(__name__)
DASHBOARD = Path(__file__).resolve().parents[4] / "dashboard" / "dist"
COOKIE = "clipit_session"
LOCAL = {"127.0.0.1", "::1", "localhost"}
OPEN_PATHS = ("/api/login", "/api/health")


class Hub:
    """Verteilt Status und Ereignisse an alle verbundenen Dashboards."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def send(self, msg: dict) -> None:
        data = json.dumps(msg, default=str)
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                self.clients.discard(ws)


class Login(BaseModel):
    pin: str


class Reject(BaseModel):
    reason: str = ""


class Manual(BaseModel):
    stream_id: str
    start: float
    end: float
    layout: str = "split"
    title: str = ""


def create_app(cfg: Settings, director: Director | None = None) -> FastAPI:
    hub = Hub()
    d = director or Director(cfg, broadcast=hub.send)
    d.broadcast = hub.send
    secret_key = hashlib.sha256((cfg.server.pin + str(cfg.paths.path("db"))).encode()).digest()
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(d.run())
        yield
        d.stop.set()
        task.cancel()

    app = FastAPI(title="ClipIt", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
    app.state.director = d
    app.state.hub = hub

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        """Statt eines nackten „Internal Server Error“ die Ursache zeigen (und ins Log schreiben)."""
        log.exception("Fehler bei %s %s", request.method, request.url.path)
        hint = ""
        if isinstance(exc, PermissionError):
            hint = ("macOS verweigert den Zugriff. Liegt ClipIt in Schreibtisch, Dokumente oder Downloads? "
                    "Dann Repo nach ~/ClipIt-src verschieben oder dem Dienst Festplattenvollzugriff geben (docs/08-betrieb.md).")
        return JSONResponse({"detail": f"{type(exc).__name__}: {exc}", "hint": hint,
                             "log": "~/ClipIt/logs/clipit.log"}, status_code=500)

    def token() -> str:
        exp = str(int(time.time()) + 30 * 86400)
        sig = hmac.new(secret_key, exp.encode(), hashlib.sha256).hexdigest()
        return f"{exp}.{sig}"

    def valid(tok: str | None) -> bool:
        if not tok or "." not in tok:
            return False
        exp, sig = tok.split(".", 1)
        good = hmac.new(secret_key, exp.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and exp.isdigit() and int(exp) > time.time()

    def allowed(host: str | None, cookies, query) -> bool:
        if not cfg.server.pin or (host in LOCAL):
            return True
        if cfg.server.trigger_key and secrets.compare_digest(query.get("key", ""), cfg.server.trigger_key):
            return True
        return valid(cookies.get(COOKIE))

    @app.middleware("http")
    async def auth(request: Request, call_next):
        path = request.url.path
        if (path.startswith("/api") or path.startswith("/media")) and not path.startswith(OPEN_PATHS):
            if not allowed(request.client.host if request.client else None, request.cookies, request.query_params):
                return JSONResponse({"detail": "PIN erforderlich"}, status_code=401)
        return await call_next(request)

    # -------------------------------------------------------------- Sitzung
    @app.get("/api/health")
    async def health():
        return {"ok": True, "pin": bool(cfg.server.pin)}

    @app.post("/api/login")
    async def login(body: Login):
        if cfg.server.pin and not secrets.compare_digest(body.pin, cfg.server.pin):
            await asyncio.sleep(1)
            raise HTTPException(401, "Falsche PIN")
        resp = JSONResponse({"ok": True})
        resp.set_cookie(COOKIE, token(), max_age=30 * 86400, httponly=True, samesite="lax")
        return resp

    @app.get("/api/session")
    async def session():
        return {"ok": True}

    # -------------------------------------------------------------- Status
    @app.get("/api/status")
    async def status():
        return await asyncio.to_thread(d.status)

    @app.get("/api/events")
    async def events(limit: int = 50):
        return d.db.events(limit)

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        host = sock.client.host if sock.client else None
        if not allowed(host, sock.cookies, sock.query_params):
            await sock.close(code=4401)
            return
        await sock.accept()
        hub.clients.add(sock)
        try:
            await sock.send_text(json.dumps({"type": "status", "status": await asyncio.to_thread(d.status)}, default=str))
            while True:
                await sock.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(sock)

    # -------------------------------------------------------------- Auslöser
    @app.api_route("/api/trigger/{source}", methods=["GET", "POST"])
    async def trigger(source: str, note: str = ""):
        try:
            src = Source(source)
        except ValueError:
            raise HTTPException(400, "Quelle: deck, voice, manual")
        await d.trigger(src, note=note)
        return {"ok": True, "t": time.time()}

    # -------------------------------------------------------------- Clips
    def clip_or_404(cid: str):
        r = d.db.clip(cid)
        if not r:
            raise HTTPException(404, "Clip unbekannt")
        return r

    @app.get("/api/clips")
    async def clips(status: str = "", day: str = "", stream: str = ""):
        sts = [Status(s) for s in status.split(",") if s] or None
        return [r.model_dump() for r in d.db.clips(stream_id=stream or None, status=sts, day=day or None)]

    @app.get("/api/clips/{cid}")
    async def clip(cid: str):
        return clip_or_404(cid).model_dump()

    @app.patch("/api/clips/{cid}")
    async def update(cid: str, changes: dict):
        try:
            return (await d.update(cid, changes)).model_dump()
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/clips/{cid}/approve")
    async def approve(cid: str):
        try:
            return (await d.approve(cid)).model_dump()
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/clips/{cid}/reject")
    async def reject(cid: str, body: Reject):
        return (await d.reject(cid, body.reason)).model_dump()

    @app.post("/api/clips/{cid}/rerender")
    async def rerender(cid: str):
        return (await d.update(cid, {})).model_dump()

    @app.post("/api/clips")
    async def manual(body: Manual):
        if body.end <= body.start:
            raise HTTPException(400, "Ende vor Start")
        return (await d.manual_clip(body.stream_id, body.start, body.end, body.layout, body.title)).model_dump()

    @app.get("/api/clips/{cid}/context")
    async def context(cid: str, pad: float = 30):
        """Transkript und Signale um den Clip herum, für den Editor."""
        r = clip_or_404(cid)
        span = r.span()
        t0, t1 = span.start - pad, span.end + pad
        return {"t0": t0, "t1": t1, "words": [w.model_dump() for w in d.db.words(r.stream_id, t0, t1)],
                "signals": [s.model_dump() for s in d.db.signals(r.stream_id, t0, t1)]}

    @app.get("/api/clips/{cid}/source.mp4")
    async def source_preview(cid: str, pad: float = 30):
        """Vorschau des Quellmaterials um den Clip (Facecam oder Game, 540p), für die Trimmleiste."""
        r = clip_or_404(cid)
        span = r.span()
        rng = Range(start=span.start - pad, end=span.end + pad)
        out = d.work / r.stream_id / r.id / f"source_{int(rng.start)}_{int(rng.end)}.mp4"
        if not out.exists():
            srcs = d.sources(r.stream_id, rng)
            role = "game" if r.layout.value != "facecam" and "game" in srcs else "facecam"
            if role not in srcs:
                raise HTTPException(404, "Kein Quellmaterial mehr (archiviert?)")
            from ..ingest.segments import cut_for

            src = srcs[role]
            cut = cut_for(src.covering(rng), rng.start, rng.end, out.parent, "preview", src.offset)
            await asyncio.to_thread(media.run, [media.FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0",
                                                "-ss", f"{cut.offset:.3f}", "-t", f"{rng.duration:.3f}", "-i", str(cut.concat),
                                                "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
                                                "-g", "30", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out)], 600)
        return FileResponse(out, media_type="video/mp4", headers={"X-Clip-Start": str(rng.start)})

    @app.post("/api/clips/{cid}/resolve")
    async def resolve(cid: str, render: bool = False):
        r = clip_or_404(cid)
        folder = cfg.paths.path("work") / r.stream_id / r.id / "resolve"
        try:
            manifest = await asyncio.to_thread(export_for_resolve, r, d.sources(r.stream_id, r.span()), cfg.render, folder)
            result = await asyncio.to_thread(open_in_resolve, manifest, cfg.resolve, render)
        except (ResolveError, media.MediaError, RuntimeError) as e:
            raise HTTPException(500, f"Resolve: {e}")
        r.edited_in_resolve = True
        d.db.save_clip(r)
        return result

    @app.get("/media/clip/{cid}")
    async def media_clip(cid: str):
        r = clip_or_404(cid)
        if not r.output or not Path(r.output).exists():
            raise HTTPException(404, "Noch nicht gerendert")
        return FileResponse(r.output, media_type="video/mp4")

    @app.get("/media/thumb/{cid}")
    async def media_thumb(cid: str):
        r = clip_or_404(cid)
        if not r.thumbnail or not Path(r.thumbnail).exists():
            raise HTTPException(404)
        return FileResponse(r.thumbnail, media_type="image/jpeg")

    # -------------------------------------------------------------- Streams und Archiv
    @app.get("/api/streams")
    async def streams():
        out = []
        for st in d.db.streams()[:60]:
            clips_ = d.db.clips(stream_id=st["id"])
            out.append({**dict(st), "clips": len(clips_),
                        "approved": sum(1 for c in clips_ if c.status == Status.approved),
                        "open": sum(1 for c in clips_ if c.status in (Status.pending, Status.rendering, Status.ready))})
        return out

    @app.post("/api/streams/{sid}/archive")
    async def archive(sid: str, force: bool = False):
        try:
            return {"path": await d.archive(sid, force)}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, str(e))

    @app.post("/api/streams/{sid}/final")
    async def final(sid: str):
        asyncio.create_task(d.final_pass(sid))
        return {"ok": True}

    @app.post("/api/streams/{sid}/end")
    async def end(sid: str):
        _, last = d.db.stream_bounds(sid)
        d.db.end_stream(sid, last or time.time())
        asyncio.create_task(d.final_pass(sid))
        return {"ok": True}

    @app.get("/api/config")
    async def config():
        """Unkritische Einstellungen für die Einstellungsseite (keine Geheimnisse)."""
        data = cfg.model_dump()
        data["server"].pop("pin", None)
        data["server"].pop("trigger_key", None)
        return data

    if DASHBOARD.exists():
        app.mount("/", StaticFiles(directory=DASHBOARD, html=True), name="dashboard")
    else:
        @app.get("/")
        async def no_dashboard():
            return JSONResponse({"detail": "Dashboard nicht gebaut: cd dashboard && npm ci && npm run build"})

    return app
