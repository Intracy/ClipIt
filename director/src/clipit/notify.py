"""Push aufs Handy über ntfy (selbst gehostet oder ntfy.sh). Meldungen werden gebündelt."""
from __future__ import annotations

import logging
import time

import httpx

from .config import NotifyCfg

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self, cfg: NotifyCfg, dashboard_url: str = ""):
        self.cfg = cfg
        self.dashboard_url = dashboard_url
        self.pending: list[str] = []
        self.last_sent = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.ntfy_url)

    def send(self, title: str, message: str, tags: str = "clapper", priority: int = 3, click: str = "") -> None:
        if not self.enabled:
            return
        headers = {"Title": title.encode("utf-8").decode("latin-1", "ignore"), "Tags": tags, "Priority": str(priority)}
        if click or self.dashboard_url:
            headers["Click"] = click or self.dashboard_url
        try:
            httpx.post(self.cfg.ntfy_url, content=message.encode("utf-8"), headers=headers, timeout=10)
        except httpx.HTTPError as e:
            log.warning("ntfy fehlgeschlagen: %s", e)

    def queue(self, line: str) -> None:
        self.pending.append(line)

    def flush(self, force: bool = False) -> None:
        if not self.pending:
            return
        if not force and time.time() - self.last_sent < self.cfg.batch_minutes * 60:
            return
        n = len(self.pending)
        body = "\n".join(self.pending[:8]) + (f"\n… und {n - 8} weitere" if n > 8 else "")
        self.send(f"{n} neue Clip{'s' if n != 1 else ''} zum Review", body, tags="clapper,eyes",
                  click=f"{self.dashboard_url}/#/review" if self.dashboard_url else "")
        self.pending.clear()
        self.last_sent = time.time()
