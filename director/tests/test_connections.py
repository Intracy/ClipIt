import asyncio

from clipit import connections as conn
from clipit.worker import Director


def run(key, cfg, director=None, secret=lambda n: ""):
    c = conn.Check(key, key, "", "", 0)
    return asyncio.run(conn.run_one(c, cfg, director, secret))


def test_unconfigured_is_grey(cfg):
    cfg.notify.ntfy_url = ""
    assert run("claude", cfg).state == "off"
    assert run("twitch", cfg).state == "off"
    assert run("ntfy", cfg).state == "off"


def test_archive_states(cfg, tmp_path):
    cfg.paths.archive = str(tmp_path / "fehlt")
    r = run("archive", cfg)
    assert r.state == "error" and "nicht gefunden" in r.text
    (tmp_path / "nas").mkdir()
    cfg.paths.archive = str(tmp_path / "nas")
    assert run("archive", cfg).state in ("ok", "warn")


def test_disk_and_inputs(cfg):
    assert run("disk", cfg).state in ("ok", "warn", "error")
    cfg.mediamtx.api = "http://127.0.0.1:9"  # nichts lauscht
    assert run("mediamtx", cfg).state == "error"
    assert run("inputs", cfg).state == "off"


def test_monitor_snapshot(cfg):
    d = Director(cfg)
    snap = d.monitor.snapshot()
    assert {c["key"] for c in snap} >= {"obs", "mediamtx", "twitch", "claude", "archive"}
    assert all(c["state"] == "off" for c in snap)
    out = asyncio.run(d.monitor.refresh(["disk"]))
    assert next(c for c in out if c["key"] == "disk")["checked"] > 0
