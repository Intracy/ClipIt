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
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from .. import media
from .. import connections as conn
from .. import settings_store as store
from ..config import DEFAULT_PRICES, Settings
from ..models import Range, Source, Status
from ..render.captions import available_fonts
from ..resolve import ResolveError, open_in_resolve
from ..resolve.export import export as export_for_resolve
from ..worker import Director

log = logging.getLogger(__name__)
DASHBOARD = Path(__file__).resolve().parents[4] / "dashboard" / "dist"


class DashboardFiles(StaticFiles):
    """Dashboard ausliefern: index.html nie aus dem Cache (sonst zeigt der Browser nach einem Update die alte
    Oberfläche), die Dateien unter /assets tragen einen Hash im Namen und dürfen dauerhaft gecacht werden."""

    def file_response(self, full_path, stat_result, scope, status_code=200):
        resp = super().file_response(full_path, stat_result, scope, status_code)
        immutable = "/assets/" in str(full_path).replace("\\", "/")
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if immutable else "no-cache"
        return resp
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


class SettingsUpdate(BaseModel):
    config: dict | None = None
    secrets: dict[str, str] | None = None     # leer lassen = unverändert
    clear: list[str] | None = None            # Zugangsdaten löschen
    mediamtx_password: str | None = None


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

    @app.get("/api/captions/style")
    async def caption_style():
        """Schriften und Vorgaben für den Untertitel-Bereich im Editor."""
        return {"fonts": available_fonts(), "font": cfg.render.font, "max_chars": cfg.render.caption_max_chars}

    @app.get("/api/clips/{cid}/context")
    async def context(cid: str, pad: float = 30):
        """Transkript und Signale um den Clip herum, für den Editor."""
        r = clip_or_404(cid)
        span = r.span()
        t0, t1 = span.start - pad, span.end + pad
        srcs = d.sources(r.stream_id, span)
        names = {i["role"]: i["name"] for i in d.cfg.tracks.info()}
        return {"t0": t0, "t1": t1, "words": [w.model_dump() for w in d.db.words(r.stream_id, t0, t1)],
                "signals": [s.model_dump() for s in d.db.signals(r.stream_id, t0, t1)],
                "video_tracks": [{"role": v, "name": names.get(v, v)} for v in d.video_roles() if v in srcs]}

    @app.get("/api/clips/{cid}/source.mp4")
    async def source_preview(cid: str, pad: float = 30, role: str = ""):
        """Vorschau des Quellmaterials um den Clip (540p), für Trimmleiste und Layout-Vorschau.
        Ohne role: Game bzw. Facecam je nach Layout. Alle Spuren decken dieselbe Zeitspanne ab (synchron)."""
        r = clip_or_404(cid)
        span = r.span()
        rng = Range(start=span.start - pad, end=span.end + pad)
        if role and role not in d.video_roles():
            raise HTTPException(404, "Spur ohne Bild")
        tag = f"_{role}" if role else ""
        out = d.work / r.stream_id / r.id / f"source{tag}_{int(rng.start)}_{int(rng.end)}.mp4"
        if not out.exists():
            srcs = d.sources(r.stream_id, rng)
            if not role:
                role = "game" if r.layout.value != "facecam" and "game" in srcs else "facecam"
            if role not in srcs:
                raise HTTPException(404, "Kein Quellmaterial mehr (archiviert?)")
            from ..ingest.segments import cut_for

            src = srcs[role]
            cut = cut_for(src.covering(rng), rng.start, rng.end, out.parent, f"preview{tag}", src.offset)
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

    # -------------------------------------------------------------- Highlights (alle gefundenen Momente)
    MOMENT_STATUS = {"clip": "Clip erstellt", "weak": "Unter Mindest-Score", "duplicate": "Überschneidet sich mit einem Clip",
                     "budget": "Clip-Limit des Streams erreicht"}

    def moment_dict(row, started: float) -> dict:
        from ..highlights import prompts
        from ..models import Candidate

        c = Candidate.model_validate_json(row["data"])
        words = d.db.words(row["stream_id"], c.start, c.end)
        lines = []
        for line in prompts.transcript_lines(words, started).splitlines():
            stamp, _, rest = line.partition("] ")
            speaker, _, text = rest.partition(": ")
            lines.append({"t": stamp.lstrip("["), "speaker": speaker, "text": text})
        return {"id": row["id"], "stream_id": row["stream_id"], "created": row["created"], "source": row["source"],
                "start": c.start, "end": c.end, "offset": c.start - started, "duration": c.end - c.start,
                "score": c.score, "title": c.title, "hook_text": c.hook_text, "reason": c.reason,
                "layout": c.layout.value, "cold_open": c.cold_open, "status": row["status"],
                "status_label": MOMENT_STATUS.get(row["status"], row["status"]),
                "clip_id": row["clip_id"], "transcript": lines}

    @app.get("/api/moments")
    async def moments(stream: str = ""):
        rows = d.db.streams()
        counts = d.db.moment_counts()
        if not stream:
            cur = d.db.current_stream()
            stream = cur["id"] if cur else next((r["id"] for r in rows if counts.get(r["id"])), rows[0]["id"] if rows else "")
        st = d.db.get_stream(stream) if stream else None
        items = [moment_dict(m, st["started"]) for m in d.db.moments(stream)] if st else []
        return {"stream": stream, "live": bool(st and st["ended"] is None),
                "streams": [{"id": r["id"], "game": r["game"], "started": r["started"], "count": counts.get(r["id"], 0)}
                            for r in rows if counts.get(r["id"]) or r["id"] == stream],
                "moments": items}

    @app.post("/api/moments/{mid}/clip")
    async def moment_clip(mid: int):
        try:
            return (await d.clip_from_moment(mid)).model_dump()
        except KeyError:
            raise HTTPException(404, "Moment unbekannt")

    @app.get("/media/moment/{mid}.jpg")
    async def moment_frame(mid: int):
        """Standbild aus der Aufnahme: Mitte des Moments, Game bei Split-Layout, sonst Facecam."""
        from ..ingest.segments import cut_for
        from ..models import Candidate

        row = d.db.moment(mid)
        if not row:
            raise HTTPException(404)
        c = Candidate.model_validate_json(row["data"])
        out = d.work / row["stream_id"] / "moments" / f"{mid}.jpg"
        if not out.exists():
            at = c.start + min(c.end - c.start, 60) / 2
            rng = Range(start=at - 1, end=at + 1)
            srcs = {k: v for k, v in d.sources(row["stream_id"], rng).items() if v.video}
            role = "game" if c.layout.value == "split" and "game" in srcs else "facecam" if "facecam" in srcs else next(iter(srcs), None)
            if not role:
                raise HTTPException(404, "Kein Bildmaterial (archiviert?)")
            src = srcs[role]
            cut = cut_for(src.covering(rng), rng.start, rng.end, out.parent, f"frame_{mid}", src.offset)
            if not cut:
                raise HTTPException(404, "Kein Bildmaterial")
            try:
                await asyncio.to_thread(media.run, [media.FFMPEG, "-v", "error", "-y", "-f", "concat", "-safe", "0",
                                                    "-ss", f"{cut.offset + 1:.3f}", "-i", str(cut.concat), "-frames:v", "1",
                                                    "-vf", "scale=640:-2", "-q:v", "4", str(out)], 60)
            except media.MediaError as e:
                raise HTTPException(404, f"Standbild nicht möglich: {e}")
        return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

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

    # -------------------------------------------------------------- Twitch-Anmeldung (Gerätecode)
    twitch_login: dict = {}

    @app.post("/api/twitch/login")
    async def twitch_login_start():
        """Startet die Anmeldung: liefert Code und Adresse (twitch.tv/activate)."""
        import httpx

        from ..twitch_auth import DeviceLogin, TwitchAuthError
        vals = store.read_env(store.env_path())
        try:
            dl = DeviceLogin(vals.get("TWITCH_CLIENT_ID", "").strip(), vals.get("TWITCH_CLIENT_SECRET", "").strip())
            async with httpx.AsyncClient(timeout=15) as http:
                out = await dl.start(http)
        except (TwitchAuthError, httpx.HTTPError) as e:
            raise HTTPException(400, str(e))
        twitch_login["dl"] = dl
        return out

    @app.get("/api/twitch/login")
    async def twitch_login_poll():
        """Wartet auf die Bestätigung; danach Refresh-Token speichern und ClipIt neu starten."""
        import httpx

        from ..twitch_auth import TwitchAuthError
        dl = twitch_login.get("dl")
        if not dl:
            raise HTTPException(404, "Keine Anmeldung gestartet")
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                r = await dl.poll(http)
        except (TwitchAuthError, httpx.HTTPError) as e:
            twitch_login.pop("dl", None)
            raise HTTPException(400, str(e))
        if r["state"] != "ok":
            return {"state": "pending"}
        twitch_login.pop("dl", None)
        store.write_env(store.env_path(), {"TWITCH_REFRESH_TOKEN": r["refresh_token"]})
        want = d.cfg.twitch.broadcaster_login.strip().lower()
        warn = ""
        if r["login"] and want and r["login"].lower() != want:
            warn = f"Angemeldet als „{r['login']}“, eingestellt ist aber der Kanal „{d.cfg.twitch.broadcaster_login}“."
        await d.log(f"Twitch verbunden als {r['login'] or '?'} – ClipIt startet neu")
        d.stop.set()
        asyncio.get_running_loop().run_in_executor(None, store.restart_self, 1.5)
        return {"state": "ok", "login": r["login"], "scopes": r["scopes"], "warning": warn, "restart": True}

    @app.get("/api/streams/{sid}/recordings")
    async def recordings_info(sid: str):
        """Größe des Rohmaterials (für die Rückfrage vor dem Löschen)."""
        from ..archive import ArchiveError, recordings
        try:
            r = await asyncio.to_thread(recordings, d.db, d.cfg, sid)
        except ArchiveError as e:
            raise HTTPException(404, str(e))
        return {**{k: v for k, v in r.items() if k not in ("local", "nas")},
                "local_files": len(r["local"]), "nas_files": len(r["nas"])}

    @app.delete("/api/streams/{sid}/recordings")
    async def recordings_delete(sid: str):
        from ..archive import ArchiveError, delete_recordings
        try:
            r = await asyncio.to_thread(delete_recordings, d.db, d.cfg, sid)
        except ArchiveError as e:
            raise HTTPException(400, str(e))
        await d.log(f"Aufnahmen von {sid} gelöscht ({r['bytes'] / 1e9:.1f} GB)")
        return r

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

    # -------------------------------------------------------------- Einstellungen (Dashboard → Dateien)
    @app.get("/api/settings")
    async def get_settings():
        return {"config": cfg.model_dump(mode="json"), "secrets": store.secrets_state(),
                "default_prices": {k: list(v) for k, v in DEFAULT_PRICES.items()},
                "fonts": available_fonts(),
                "mediamtx": {"password_set": bool(store.mediamtx_password()), "path": str(store.mediamtx_path())},
                "files": {"config": str(store.config_path()), "env": str(store.env_path())}}

    @app.put("/api/settings")
    async def put_settings(body: SettingsUpdate):
        notes = []
        try:
            restart_mtx = False
            if body.config is not None:
                store.sender_ips(Settings.model_validate(body.config).obs)  # vorab prüfen, bevor etwas geschrieben wird
                new_cfg = store.save_config(body.config)
                notes.append("clipit.toml gespeichert")
                if store.sync_mediamtx_sender(new_cfg.obs):
                    notes.append("Erlaubte Absender in mediamtx.yml angepasst")
                    restart_mtx = True
                if store.sync_mediamtx_paths(new_cfg.tracks):
                    notes.append(f"ISO-Spuren in mediamtx.yml: {', '.join(new_cfg.tracks.all().values())}")
                    restart_mtx = True
            changed: dict[str, str | None] = {k: v.strip() for k, v in (body.secrets or {}).items()
                                              if k in store.SECRETS and v and v.strip()}
            for k in body.clear or []:
                if k in store.SECRETS:
                    changed[k] = None
            if changed:
                store.write_env(store.env_path(), changed)
                notes.append(f"{len(changed)} Zugangsdaten in .env gespeichert")
            if body.mediamtx_password:
                store.set_mediamtx_password(body.mediamtx_password.strip())
                restart_mtx = True
            if restart_mtx:
                notes.append(store.restart_mediamtx())
        except (ValueError, ValidationError) as e:
            raise HTTPException(400, str(e))
        restart = bool(notes)
        if restart:
            d.stop.set()
            asyncio.get_running_loop().run_in_executor(None, store.restart_self, 1.5)
        return {"ok": True, "notes": notes, "restart": restart}

    @app.post("/api/settings/test/{what}")
    async def test_settings(what: str, body: SettingsUpdate | None = None):
        """Testet mit den gespeicherten Werten; frisch eingetippte Zugangsdaten gehen vor."""
        from ..config import secret as saved

        typed = {k: v.strip() for k, v in ((body and body.secrets) or {}).items() if v and v.strip()}
        key = {"ntfy": "ntfy-send"}.get(what, what)
        c = conn.Check(key, key, "", "", 0)
        await conn.run_one(c, cfg, d, lambda n: typed.get(n) or saved(n))
        if what in d.monitor.checks and not typed and key == what:
            d.monitor.checks[what].state, d.monitor.checks[what].text, d.monitor.checks[what].checked = c.state, c.text, c.checked
        return {"ok": c.state == "ok", "state": c.state, "text": c.text}

    @app.get("/api/obs/discover")
    async def obs_discover(port: int = 4455):
        """Streaming-PC im Netz finden: wer hat den obs-websocket-Port offen?"""
        return {"mac": store.local_ip(), "found": await store.discover_obs(port)}

    @app.get("/api/inputs")
    async def inputs():
        return d.inputs.snapshot()

    @app.post("/api/inputs/watch")
    async def inputs_watch():
        """Live-Ansicht ist offen: Vorschau und Pegel laufen lassen (alle paar Sekunden erneut melden)."""
        d.inputs.watch()
        return {"ok": True}

    @app.get("/api/inputs/{role}/preview.jpg")
    async def input_preview(role: str):
        pv = d.inputs.previews.get(role)
        try:  # ganz lesen: das Bild wird bis zu 10× pro Sekunde ersetzt, FileResponse käme mit der Länge durcheinander
            data = pv.jpg.read_bytes() if pv else b""
        except OSError:
            data = b""
        if not data:
            raise HTTPException(404, "Kein Vorschaubild")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/inputs/{role}/live.mjpg")
    async def input_live(role: str, request: Request):
        """Flüssige Vorschau: jedes neue Vorschaubild als MJPEG-Strom (ein <img> im Dashboard spielt ihn ab).
        Hält die Vorschau am Laufen, solange der Strom offen ist."""
        pv = d.inputs.previews.get(role)
        if not pv:
            raise HTTPException(404, "Unbekannte Spur")

        async def stream():
            pinged = 0.0
            async for jpg in pv.frames():
                if await request.is_disconnected():
                    break
                if time.time() - pinged > 5:
                    d.inputs.watch()
                    pinged = time.time()
                yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode()
                       + b"\r\n\r\n" + jpg + b"\r\n")

        d.inputs.watch()
        return StreamingResponse(stream(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/api/connections")
    async def connections():
        return d.monitor.snapshot()

    @app.post("/api/connections/refresh")
    async def connections_refresh(key: str = ""):
        return await d.monitor.refresh([key] if key else None)

    def mac_ip() -> str:
        host = cfg.server.public_host
        return store.local_ip() if not host or host.endswith(".local") else host  # OBS braucht eine sichere IP

    async def iso_setup(do: bool) -> dict:
        from ..config import secret as saved
        from ..obs_setup import ObsClient, apply, plan

        if not cfg.obs.host:
            raise HTTPException(400, "Kein Streaming-PC eingetragen – Setup → Streaming-PC")
        pw = store.mediamtx_password()
        if not pw:
            raise HTTPException(400, "Kein Empfangs-Passwort – Setup → Empfang aus OBS")
        try:
            async with ObsClient(cfg.obs.host, cfg.obs.port, saved("OBS_WEBSOCKET_PASSWORD")) as obs:
                steps, info = await plan(obs, cfg.tracks.info(), mac_ip(), pw)
                done = await apply(obs, steps) if do else []
        except (OSError, TimeoutError) as e:
            raise HTTPException(502, f"OBS nicht erreichbar ({cfg.obs.host}:{cfg.obs.port}): {e}")
        except ValueError as e:
            raise HTTPException(400, str(e))
        if do and done:
            await d.log(f"OBS eingerichtet: {len(done)} Änderungen an den ISO-Szenen")
        return {"info": info, "steps": [s.public() for s in steps], "done": done}

    @app.get("/api/obs/iso-setup")
    async def obs_iso_plan():
        """Nur lesen: was „ISO-Szenen in OBS anlegen“ ändern würde."""
        return await iso_setup(False)

    @app.post("/api/obs/iso-setup")
    async def obs_iso_apply():
        """Legt fehlende ISO-Szenen, Quellen und Source-Record-Filter im laufenden OBS an."""
        return await iso_setup(True)

    @app.get("/api/obs/export")
    async def obs_export(canvas: str = "1440", sync_file: str = "", platform: str = "windows", iso: bool = False,
                         codec: str = "h264"):
        """Szenensammlung (alle ISO-Spuren aus dem Setup), Profil und Sync-Clip als ZIP – mit IP und
        Empfangs-Passwort dieses Mac Mini. iso=1: nur die ISO-Szenen mit ihren Quellen, ohne Profil."""
        import io
        import tempfile
        import zipfile

        from ..obs_export import ENCODERS, KINDS, write

        if platform not in KINDS or (platform, codec) not in ENCODERS:
            raise HTTPException(400, "Plattform/Codec: windows+h264, mac+h264 oder mac+hevc")
        pw = store.mediamtx_password()
        if not pw:
            raise HTTPException(400, "Kein Empfangs-Passwort in mediamtx.yml – erst unter Setup → Empfang setzen")
        size = (2560, 1440) if canvas == "1440" else (1920, 1080)
        host = mac_ip()
        sync = sync_file or ("~/ClipIt/clipit-sync.mp4" if platform == "mac" else "C:/ClipIt/clipit-sync.mp4")
        buf = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmp:
            files = write(Path(tmp), host, pw, size, sync, platform, cfg.tracks.extra, iso, codec,
                          [r for r, c in cfg.tracks.core.items() if c.audio_only])
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for f in files:
                    z.write(f, f.relative_to(tmp))
                for cand in (store.config_path().parent / "clipit-sync.mp4",
                             Path(__file__).resolve().parents[4] / "obs" / "clipit-sync.mp4"):
                    if cand.exists():
                        z.write(cand, "clipit-sync.mp4")
                        break
        tag = f"{'ISO-' if iso else ''}{platform}-{canvas}p"
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="ClipIt-OBS-{tag}.zip"'})

    if DASHBOARD.exists():
        app.mount("/", DashboardFiles(directory=DASHBOARD, html=True), name="dashboard")
    else:
        @app.get("/")
        async def no_dashboard():
            return JSONResponse({"detail": "Dashboard nicht gebaut: cd dashboard && npm ci && npm run build"})

    return app
