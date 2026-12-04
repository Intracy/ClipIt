"""Systemwerte für die Live-Ansicht: CPU, GPU, RAM, SSD, Netzwerk und MediaMTX-Eingänge."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import psutil


class Metrics:
    def __init__(self, recordings: Path, mediamtx_api: str):
        self.recordings = recordings
        self.api = mediamtx_api.rstrip("/")
        self._net = (time.time(), psutil.net_io_counters())
        self._gpu: dict = {}
        self._gpu_t = 0.0
        self._macmon = shutil.which("macmon")

    def gpu(self) -> dict:
        """GPU-Auslastung über `macmon pipe` (brew install macmon), höchstens alle 5 s abgefragt."""
        if not self._macmon or time.time() - self._gpu_t < 5:
            return self._gpu
        self._gpu_t = time.time()
        try:
            out = subprocess.run([self._macmon, "pipe", "-s", "1", "-i", "200"], capture_output=True, text=True, timeout=4).stdout
            data = json.loads(out.strip().splitlines()[-1])
            usage = data.get("gpu_usage", 0)
            usage = usage[1] if isinstance(usage, (list, tuple)) else usage
            temp = data.get("temp") or {}
            self._gpu = {"gpu": round(float(usage) * 100, 1),
                         "temp": temp.get("gpu_temp_avg") if isinstance(temp, dict) else None,
                         "power_w": round(float(data.get("all_power", 0) or 0), 1)}
        except Exception:  # noqa: BLE001 – macmon-Ausgabe ändert sich je nach Version; GPU-Wert ist optional
            pass
        return self._gpu

    def system(self) -> dict:
        now, cur = time.time(), psutil.net_io_counters()
        t0, prev = self._net
        dt = max(now - t0, 0.1)
        self._net = (now, cur)
        vm = psutil.virtual_memory()
        try:
            du = psutil.disk_usage(str(self.recordings if self.recordings.exists() else Path.home()))
            disk = {"used_gb": round(du.used / 1e9, 1), "free_gb": round(du.free / 1e9, 1), "percent": du.percent}
        except OSError:
            disk = {}
        return {
            "cpu": psutil.cpu_percent(interval=None), "ram": vm.percent, "ram_used_gb": round(vm.used / 1e9, 1),
            "ram_total_gb": round(vm.total / 1e9, 1), "disk": disk, **self.gpu(),
            "net_in_mbit": round((cur.bytes_recv - prev.bytes_recv) * 8 / dt / 1e6, 1),
            "net_out_mbit": round((cur.bytes_sent - prev.bytes_sent) * 8 / dt / 1e6, 1),
        }

    def inputs(self) -> list[dict]:
        """Eingänge laut MediaMTX-API (/v3/paths/list)."""
        try:
            items = httpx.get(f"{self.api}/v3/paths/list", timeout=2).json().get("items", [])
        except (httpx.HTTPError, ValueError):
            return []
        out = []
        for it in items:
            tracks = it.get("tracks") or []
            out.append({"name": it.get("name"), "ready": bool(it.get("ready")),
                        "tracks": [t if isinstance(t, str) else t.get("codec", "") for t in tracks],
                        "bytes": it.get("bytesReceived", 0), "since": it.get("readyTime")})
        return out
