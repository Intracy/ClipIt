from pathlib import Path

import pytest

from clipit import config as config_mod
from clipit import settings_store as store
from clipit.config import Settings

REPO = Path(__file__).resolve().parents[2]


def test_old_url_migrates_to_host_and_port():
    s = Settings.model_validate({"obs": {"url": "ws://192.168.0.20:4460"}})
    assert (s.obs.host, s.obs.port, s.obs.ws_url) == ("192.168.0.20", 4460, "ws://192.168.0.20:4460")
    assert "url" not in s.model_dump()["obs"]
    assert Settings().obs.ws_url == ""
    with pytest.raises(ValueError):
        Settings.model_validate({"obs": {"host": "kein host"}})


def test_sender_ips_written_to_mediamtx(tmp_path, monkeypatch):
    cfg_file = tmp_path / "clipit.toml"
    monkeypatch.setattr(config_mod, "_CURRENT", cfg_file)
    (tmp_path / "mediamtx.yml").write_text((REPO / "config/mediamtx/mediamtx.yml").read_text())
    obs = Settings.model_validate({"obs": {"host": "192.168.1.20", "restrict_sender": True}}).obs
    assert store.sync_mediamtx_sender(obs)
    text = (tmp_path / "mediamtx.yml").read_text()
    assert 'ips: ["192.168.1.20/32"]' in text
    assert not store.sync_mediamtx_sender(obs)  # unverändert → kein Neustart
    obs.restrict_sender = False
    assert store.sync_mediamtx_sender(obs)
    assert "192.168.0.0/16" in (tmp_path / "mediamtx.yml").read_text()
    obs.host, obs.restrict_sender = "gaming-pc", True
    with pytest.raises(ValueError):
        store.sync_mediamtx_sender(obs)
