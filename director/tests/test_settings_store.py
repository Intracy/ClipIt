import io
import tomllib
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from clipit import config as config_mod
from clipit import settings_store as store
from clipit.api.app import create_app
from clipit.worker import Director

REPO = Path(__file__).resolve().parents[2]


def setup(tmp_path, cfg, monkeypatch):
    cfg_file = tmp_path / "home" / "clipit.toml"
    cfg_file.parent.mkdir()
    monkeypatch.setattr(config_mod, "_CURRENT", cfg_file)
    (cfg_file.parent / ".env").write_text("# Kommentar bleibt\nANTHROPIC_API_KEY=sk-alt-123456789\nOTHER=x\n")
    (cfg_file.parent / "mediamtx.yml").write_text((REPO / "config/mediamtx/mediamtx.yml").read_text())
    restarts = []
    monkeypatch.setattr(store, "restart_self", lambda delay=1.0: restarts.append(delay))
    monkeypatch.setattr(store, "restart_mediamtx", lambda: "MediaMTX neu gestartet")
    d = Director(cfg)
    d.run = lambda: __import__("asyncio").sleep(0)
    return cfg_file, TestClient(create_app(cfg, d), client=("127.0.0.1", 1)), restarts


def test_settings_roundtrip(tmp_path, cfg, monkeypatch):
    cfg_file, c, restarts = setup(tmp_path, cfg, monkeypatch)
    s = c.get("/api/settings").json()
    assert s["secrets"]["ANTHROPIC_API_KEY"]["set"] and "sk-alt" not in str(s)
    assert s["secrets"]["TWITCH_CLIENT_ID"]["set"] is False
    conf = s["config"]
    conf["twitch"]["broadcaster_login"] = "tobi"
    conf["chat"]["emotes"]["laugh"].append("tobiLOL")
    r = c.put("/api/settings", json={"config": conf, "secrets": {"TWITCH_CLIENT_ID": " abc ", "ANTHROPIC_API_KEY": ""},
                                     "mediamtx_password": "neuesPasswort123"})
    assert r.status_code == 200 and r.json()["restart"]
    data = tomllib.loads(cfg_file.read_text())
    assert data["twitch"]["broadcaster_login"] == "tobi" and "tobiLOL" in data["chat"]["emotes"]["laugh"]
    env = (cfg_file.parent / ".env").read_text()
    assert "# Kommentar bleibt" in env and "TWITCH_CLIENT_ID=abc" in env and "ANTHROPIC_API_KEY=sk-alt-123456789" in env
    assert oct((cfg_file.parent / ".env").stat().st_mode)[-3:] == "600"
    assert store.mediamtx_password() == "neuesPasswort123"
    assert restarts


def test_settings_validation_and_password_rules(tmp_path, cfg, monkeypatch):
    _, c, restarts = setup(tmp_path, cfg, monkeypatch)
    conf = c.get("/api/settings").json()["config"]
    conf["claude"]["min_score"] = "viel"
    assert c.put("/api/settings", json={"config": conf}).status_code == 400
    assert c.put("/api/settings", json={"mediamtx_password": "a b"}).status_code == 400
    assert not restarts


def test_mediamtx_password_quoted(tmp_path, cfg, monkeypatch):
    """Ein Passwort, das YAML als Zahl liest, darf MediaMTX ≥ 1.22 nicht lahmlegen."""
    import shutil
    import subprocess

    setup(tmp_path, cfg, monkeypatch)
    for pw in ("123456", "1e5000", "0x1f2e"):
        store.set_mediamtx_password(pw)
        assert f'pass: "{pw}"' in store.mediamtx_path().read_text()
        assert store.mediamtx_password() == pw
    store.set_mediamtx_password("geheim123")  # alter Wert ohne Anführungszeichen wird ebenfalls ersetzt
    assert store.mediamtx_password() == "geheim123"
    if shutil.which("mediamtx"):
        store.set_mediamtx_password("123456")
        try:
            out = subprocess.run(["mediamtx", str(store.mediamtx_path())], capture_output=True, text=True, timeout=2)
            log = out.stdout + out.stderr
        except subprocess.TimeoutExpired as e:  # läuft = Konfiguration angenommen
            log = (e.stdout or b"").decode() + (e.stderr or b"").decode()
        assert "unmarshal" not in log and "not supported" not in log, log


def test_obs_export_zip(tmp_path, cfg, monkeypatch):
    _, c, _ = setup(tmp_path, cfg, monkeypatch)
    store.set_mediamtx_password("geheim123")
    r = c.get("/api/obs/export?canvas=1080")
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "ClipIt-Szenen-1080p.json" in names and "ClipIt-Profil-1080p/basic.ini" in names and "clipit-sync.mp4" in names
    assert "pass=geheim123" in z.read("ClipIt-Szenen-1080p.json").decode()
