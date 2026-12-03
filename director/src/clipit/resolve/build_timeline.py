"""Baut aus einem ClipIt-Manifest eine 9:16-Timeline in DaVinci Resolve Studio.

Läuft auf dem Mac Mini neben dem laufenden Resolve (externe Skriptsteuerung: Resolve →
Einstellungen → System → Allgemein → „Externe Skriptsteuerung: Lokal“).
Bewusst ohne Abhängigkeiten von ClipIt, damit das Skript auch über den Resolve-MCP
(run_script) oder aus Resolves eigenem Skriptmenü laufen kann:

    python3 build_timeline.py /pfad/zum/manifest.json [--render]

Spuren: V1 Game, V2 Facecam, V3 Untertitel (Alpha) · A1 Facecam/Mic, A2 Game, A3 Gäste.
"""
from __future__ import annotations

import json
import os
import sys
import time

RESOLVE_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
RESOLVE_LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
PROJECT = os.environ.get("CLIPIT_RESOLVE_PROJECT", "ClipIt")


def connect():
    try:
        return resolve  # type: ignore[name-defined]  # noqa: F821 – im Resolve-Skriptkontext vorhanden
    except NameError:
        pass
    os.environ.setdefault("RESOLVE_SCRIPT_API", RESOLVE_API)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", RESOLVE_LIB)
    sys.path.append(os.path.join(os.environ["RESOLVE_SCRIPT_API"], "Modules"))
    import DaVinciResolveScript as dvr  # type: ignore

    r = dvr.scriptapp("Resolve")
    if r is None:
        raise RuntimeError("Resolve läuft nicht oder externe Skriptsteuerung ist aus")
    return r


def transform_for(panel: dict, out_w: int, out_h: int) -> dict:
    # Gleiche Rechnung wie clipit.resolve.export.transform_for (hier dupliziert, damit das Skript allein läuft).
    c, d = panel["crop"], panel["dest"]
    sw, sh = panel["src_w"], panel["src_h"]
    zoom = d["w"] / c["w"]
    dx = c["x"] + c["w"] / 2 - sw / 2
    dy = c["y"] + c["h"] / 2 - sh / 2
    tx = d["x"] + d["w"] / 2 - out_w / 2
    ty = d["y"] + d["h"] / 2 - out_h / 2
    return {"ZoomX": round(zoom, 5), "ZoomY": round(zoom, 5), "Pan": round(tx - zoom * dx, 2),
            "Tilt": round(-(ty - zoom * dy), 2), "CropLeft": float(c["x"]), "CropRight": float(sw - c["x"] - c["w"]),
            "CropTop": float(c["y"]), "CropBottom": float(sh - c["y"] - c["h"]), "CropRetain": True}


def project(r):
    pm = r.GetProjectManager()
    cur = pm.GetCurrentProject()
    if cur and cur.GetName() == PROJECT:
        return cur
    return pm.LoadProject(PROJECT) or pm.CreateProject(PROJECT)


def build(manifest_path: str, render_after: bool = False) -> dict:
    with open(manifest_path, encoding="utf-8") as fh:
        m = json.load(fh)
    r = connect()
    proj = project(r)
    if proj is None:
        raise RuntimeError(f"Projekt {PROJECT} ließ sich weder laden noch anlegen")
    W, H, fps = m["width"], m["height"], m["fps"]
    pool = proj.GetMediaPool()
    root = pool.GetRootFolder()
    folder = pool.AddSubFolder(root, f"{m['id']} {m['title']}"[:60]) or root
    pool.SetCurrentFolder(folder)

    name = f"{m['title']} [{m['id']}]"[:80]
    tl = pool.CreateEmptyTimeline(name) or pool.CreateEmptyTimeline(f"{name} {int(time.time())}")
    if tl is None:
        raise RuntimeError("Timeline konnte nicht angelegt werden")
    tl.SetSettings({"useCustomSettings": "1", "timelineResolutionWidth": str(W), "timelineResolutionHeight": str(H),
                    "timelineFrameRate": str(fps), "timelineInputResMismatchBehavior": "centerCrop"})
    proj.SetCurrentTimeline(tl)
    while tl.GetTrackCount("video") < 3:
        tl.AddTrack("video")
    while tl.GetTrackCount("audio") < 3:
        tl.AddTrack("audio", "stereo")
    for i, n in enumerate(("Game", "Facecam", "Untertitel"), 1):
        tl.SetTrackName("video", i, n)
    for i, n in enumerate(("Mic", "Game", "Gäste"), 1):
        tl.SetTrackName("audio", i, n)

    vtrack = {"game": 1, "facecam": 2}
    atrack = {"facecam": 1, "game": 2, "guests": 3}
    panels = {p["track"]: p for p in m["panels"]}
    start = tl.GetStartFrame()
    record = start
    for sec in m["sections"]:
        frames = int(round(sec["duration"] * fps))
        for track, path in sec["files"].items():
            items = pool.ImportMedia([path])
            if not items:
                continue
            mpi = items[0]
            if track in panels:
                placed = pool.AppendToTimeline([{"mediaPoolItem": mpi, "startFrame": 0, "endFrame": frames - 1,
                                                 "trackIndex": vtrack[track], "recordFrame": record, "mediaType": 1}])
                for it in placed or []:
                    for k, v in transform_for(panels[track], W, H).items():
                        it.SetProperty(k, v)
            pool.AppendToTimeline([{"mediaPoolItem": mpi, "startFrame": 0, "endFrame": frames - 1,
                                    "trackIndex": atrack.get(track, 3), "recordFrame": record, "mediaType": 2}])
            if track == "game":
                for it in tl.GetItemListInTrack("audio", 2) or []:
                    it.SetProperty("AudioVolume", m.get("game_volume_db", -4.4))
        tl.AddMarker(record - start, "Purple", sec["name"], "", 1)
        record += frames

    if m.get("captions"):
        caps = pool.ImportMedia([m["captions"]])
        if caps:
            pool.AppendToTimeline([{"mediaPoolItem": caps[0], "trackIndex": 3, "recordFrame": start, "mediaType": 1}])
    if m.get("srt"):
        pool.ImportMedia([m["srt"]])  # liegt im Media Pool, falls Resolve-Untertitel gewünscht sind

    r.OpenPage("edit")
    result = {"project": PROJECT, "timeline": tl.GetName(), "frames": record - start}
    if render_after:
        result["render"] = render(r, proj, m)
    return result


def render(r, proj, m: dict) -> str:
    out_dir = os.path.dirname(m["sections"][0]["files"].get("facecam") or m["captions"])
    proj.SetRenderSettings({"SelectAllFrames": True, "TargetDir": out_dir, "CustomName": f"{m['id']}_resolve",
                            "FormatWidth": m["width"], "FormatHeight": m["height"], "FrameRate": float(m["fps"])})
    proj.SetCurrentRenderFormatAndCodec("mp4", "H264")
    job = proj.AddRenderJob()
    proj.StartRendering([job])
    while proj.IsRenderingInProgress():
        time.sleep(1)
    return os.path.join(out_dir, f"{m['id']}_resolve.mp4")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    print(json.dumps(build(sys.argv[1], "--render" in sys.argv), ensure_ascii=False))
