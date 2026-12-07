// Schnell-Editor (MacBook): Ein-/Ausstieg, Cold Open, Layout, Titel, Hook und Untertitel.
// Änderungen landen im Rezept, der Director rendert neu. Für Feinschnitt: „In Resolve öffnen“.
import { useEffect, useMemo, useRef, useState } from 'react';
import { api, clipVideo, fmtDur, sourceVideo, type CaptionWord, type Clip, type ClipContext, type Layout, type Range, type Signal } from '../api';
import { TopBar } from '../App';
import { go, useLive, useSnack } from '../store';

const MAX = 60;

export function EditorPage({ id }: { id?: string }) {
  const snack = useSnack();
  const mainSpeaker = useLive().status?.main_speaker ?? 'Tobias';
  const [clip, setClip] = useState<Clip | null>(null);
  const [ctx, setCtx] = useState<ClipContext | null>(null);
  const [slots, setSlots] = useState<Record<string, string>>({});
  const [main, setMain] = useState<Range | null>(null);
  const [cold, setCold] = useState<Range | null>(null);
  const [layout, setLayout] = useState<Layout>('split');
  const [title, setTitle] = useState('');
  const [hook, setHook] = useState('');
  const [captionsOn, setCaptionsOn] = useState(true);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [font, setFont] = useState('');               // leer = Vorgabe aus den Einstellungen
  const [maxChars, setMaxChars] = useState<number | null>(null);
  const [style, setStyle] = useState<{ fonts: string[]; font: string; max_chars: number } | null>(null);
  const [now, setNow] = useState(0);
  const [busy, setBusy] = useState(false);
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    if (!id) return;
    api.clip(id).then((c) => {
      setClip(c); setMain(c.main); setCold(c.cold_open); setLayout(c.layout); setSlots(c.panel_tracks ?? {}); setTitle(c.title); setHook(c.hook_text);
      setCaptionsOn(c.captions_enabled); setFont(c.caption_font ?? ''); setMaxChars(c.caption_max_chars ?? null); setEdits({});
    }).catch((e) => snack((e as Error).message, true));
    api.captionStyle().then(setStyle).catch(() => undefined);
    api.context(id).then(setCtx).catch(() => undefined);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const total = (main ? main.end - main.start : 0) + (cold ? cold.end - cold.start : 0);
  const tooLong = total > MAX + 0.01;

  // Quellvideo beginnt bei ctx.t0 (Server: Clip-Spanne ± 30 s)
  const toVideo = (t: number) => (ctx ? t - ctx.t0 : 0);
  const seek = (t: number) => { if (video.current) { video.current.currentTime = toVideo(t); video.current.play().catch(() => undefined); } };
  useEffect(() => {
    const v = video.current;
    if (!v || !ctx) return;
    const on = () => {
      const t = ctx.t0 + v.currentTime;
      setNow(t);
      if (main && t > main.end && t < main.end + 0.3) v.pause();
    };
    v.addEventListener('timeupdate', on);
    return () => v.removeEventListener('timeupdate', on);
  }, [ctx, main]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!main || (e.target as HTMLElement).tagName === 'INPUT' || (e.target as HTMLElement).tagName === 'TEXTAREA') return;
      if (e.key === 'i') setMain({ ...main, start: Math.min(now, main.end - 1) });
      if (e.key === 'o') setMain({ ...main, end: Math.max(now, main.start + 1) });
      if (e.key === ' ') { e.preventDefault(); const v = video.current; if (v) { if (v.paused) v.play(); else v.pause(); } }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  // Wörter, auf die sich die Korrekturen (edits) beziehen: das Transkript rund um den Clip oder, falls das
  // nicht geladen werden kann, die gespeicherten Untertitel des Clips.
  const base: CaptionWord[] = useMemo(() => (ctx ? ctx.words : clip?.captions ?? []), [ctx, clip]);
  const captions: CaptionWord[] = useMemo(() => {
    if (!main) return [];
    const spans = [main, ...(cold ? [cold] : [])];
    return base
      .map((w, i) => ({ ...w, text: edits[i] ?? w.text }))
      .filter((w) => w.text.trim() && (!ctx || spans.some((s) => w.t1 > s.start && w.t0 < s.end)))
      .map(({ t0, t1, text, speaker }) => ({ t0, t1, text, speaker }));
  }, [base, ctx, main, cold, edits]);

  const effChars = maxChars ?? style?.max_chars ?? 18;
  const effFont = font || style?.font || 'Space Grotesk';
  const lines = useMemo(() => (main ? captionLines(base, edits, cold ? [cold, main] : [main], effChars) : []),
    [base, edits, main, cold, effChars]);
  const editLine = (idx: number[], value: string) => {
    const tokens = value.split(/\s+/).filter(Boolean);
    const next = { ...edits };
    idx.forEach((wi, k) => { next[wi] = k < idx.length - 1 ? (tokens[k] ?? '') : tokens.slice(k).join(' '); });
    setEdits(next);
  };

  const save = async () => {
    if (!clip || !main) return;
    setBusy(true);
    try {
      const changes: Partial<Clip> = { main, cold_open: cold, layout, panel_tracks: slots, title, hook_text: hook, captions_enabled: captionsOn,
        caption_font: font || null, caption_max_chars: maxChars };
      if (Object.keys(edits).length || ctx) changes.captions = captions;
      const c = await api.update(clip.id, changes);
      setClip(c); setEdits({}); snack('Gespeichert – wird neu gerendert');
    } catch (e) { snack((e as Error).message, true); }
    finally { setBusy(false); }
  };

  const toResolve = async () => {
    if (!clip) return;
    setBusy(true);
    try { const r = await api.resolve(clip.id); snack(`In Resolve geöffnet: ${r.timeline ?? ''}`); }
    catch (e) { snack((e as Error).message, true); }
    finally { setBusy(false); }
  };

  if (!id) return <div className="page"><div className="empty">Kein Clip gewählt.</div></div>;
  if (!clip || !main) return <div className="page"><div className="spinner" style={{ margin: 40 }} /></div>;

  return (
    <>
      <TopBar title="Bearbeiten">
        <button className="btn text" onClick={() => go('review')}><span className="ms">arrow_back</span>Review</button>
        <button className="btn outlined" onClick={toResolve} disabled={busy}><span className="ms">open_in_new</span>In Resolve öffnen</button>
        <button className="btn" onClick={save} disabled={busy || tooLong}><span className="ms">save</span>Speichern & rendern</button>
      </TopBar>
      <div className="page">
        <div className="editor">
          <div className="list">
            <span className="label">Ergebnis v{clip.version}</span>
            {clip.output && clip.status !== 'pending' && clip.status !== 'rendering'
              ? <video className="vid" src={clipVideo(clip)} controls playsInline />
              : <div className="vid" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}><div className="spinner" /></div>}
          </div>
          <div className="list" style={{ gap: 20 }}>
            <section className="card">
              <div className="row">
                <span className="label grow">Quelle · Ein/Aus mit <span className="kbd">I</span> <span className="kbd">O</span>, Wiedergabe <span className="kbd">Leertaste</span></span>
                <span className={`tag`} style={{ color: tooLong ? 'var(--error)' : undefined }}>{fmtDur(total)} / 1:00</span>
              </div>
              <video ref={video} src={sourceVideo(clip)} controls playsInline style={{ width: '100%', borderRadius: 12, background: '#000', maxHeight: 340 }} />
              {ctx && <Trim ctx={ctx} main={main} cold={cold} now={now} onMain={setMain} onSeek={seek} />}
              <div className="row">
                <button className="btn tonal" onClick={() => seek(main.start)}><span className="ms">play_arrow</span>Ab Einstieg</button>
                {cold
                  ? <button className="btn text" onClick={() => setCold(null)}><span className="ms">remove</span>Cold Open entfernen</button>
                  : <button className="btn text" onClick={() => setCold({ start: Math.max(main.start, now - 2), end: Math.max(main.start, now - 2) + 2.5 })}>
                    <span className="ms">bolt</span>Cold Open ab Abspielposition</button>}
                {cold && <span className="small muted">Cold Open {fmtDur(cold.end - cold.start)} wird vorangestellt</span>}
              </div>
            </section>

            <section className="card">
              <span className="label">Layout</span>
              <div className="segmented">
                {([['split', 'Facecam + Game'], ['facecam', 'Nur Facecam'], ['game', 'Nur Game']] as [Layout, string][]).map(([v, l]) =>
                  <button key={v} className={layout === v ? 'on' : ''} onClick={() => setLayout(v)}>{l}</button>)}
              </div>
              <LayoutPreview clip={clip} layout={layout} slots={slots} tracks={ctx?.video_tracks ?? []} master={video}
                onSlot={(slot, role) => setSlots({ ...slots, [slot]: role })}
                dirty={layout !== clip.layout || JSON.stringify(slotOf(slots)) !== JSON.stringify(slotOf(clip.panel_tracks ?? {}))} />
              <label className="field"><span>Titel</span><input value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} /></label>
              <label className="field"><span>Hook-Einblendung (erste 2,5 s)</span><input value={hook} maxLength={60} onChange={(e) => setHook(e.target.value)} /></label>
            </section>

            <section className="card">
              <div className="row">
                <span className="label grow">Untertitel</span>
                <label className="switch"><input type="checkbox" checked={captionsOn} onChange={(e) => setCaptionsOn(e.target.checked)} />einblenden</label>
              </div>
              <div className="row" style={{ alignItems: 'flex-start' }}>
                <label className="field grow"><span>Schrift</span>
                  <select value={font} onChange={(e) => setFont(e.target.value)}>
                    <option value="">Vorgabe ({style?.font ?? 'Space Grotesk'})</option>
                    {(style?.fonts ?? []).map((f) => <option key={f} value={f} style={{ fontFamily: f }}>{f}</option>)}
                    {font && !(style?.fonts ?? []).includes(font) && <option value={font}>{font}</option>}
                  </select></label>
                <label className="field" style={{ width: 200 }}><span>Max. Zeichen pro Einblendung</span>
                  <input type="number" min={6} max={40} placeholder={`Vorgabe ${style?.max_chars ?? 18}`} value={maxChars ?? ''}
                    onChange={(e) => setMaxChars(e.target.value === '' ? null : Math.min(40, Math.max(6, Number(e.target.value))))} /></label>
              </div>
              <span className="hint">So wird der Text im Clip aufgeteilt (höchstens 3 Wörter je Einblendung). Text direkt korrigieren,
                Enter oder Klick daneben übernimmt; leeren entfernt die Einblendung. Wirksam mit „Speichern & rendern“.</span>
              <div className="cap-lines" style={{ opacity: captionsOn ? 1 : 0.45 }}>
                {lines.length === 0 && <span className="small muted">Kein gesprochener Text im Clip.</span>}
                {lines.map((l) => (
                  <div key={`${l.at.toFixed(2)}:${l.idx.join("-")}:${l.text}`} className={`cap-line${l.speaker !== mainSpeaker ? ' guest' : ''}${l.edited ? ' edited' : ''}`}>
                    <button className="btn text cap-t" title="In der Quelle abspielen" onClick={() => seek(l.t0)}>{fmtDur(l.at)}</button>
                    <input defaultValue={l.text} style={{ fontFamily: effFont }} aria-label={`Untertitel bei ${fmtDur(l.at)}`}
                      onBlur={(e) => { if (e.currentTarget.value !== l.text) editLine(l.idx, e.currentTarget.value); }}
                      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { e.currentTarget.value = l.text; e.currentTarget.blur(); } }} />
                    <span className={`cap-n${l.text.length > effChars ? ' over' : ''}`}>{l.text.length}</span>
                  </div>
                ))}
              </div>
              {Object.keys(edits).length > 0 && (
                <div className="row"><span className="small muted grow">{Object.keys(edits).length === 1 ? "1 Wort" : `${Object.keys(edits).length} Wörter`} geändert</span>
                  <button className="btn text" onClick={() => setEdits({})}><span className="ms">undo</span>Änderungen verwerfen</button></div>)}
            </section>

            {ctx && (
              <section className="card">
                <span className="label">Transkript · Klick springt hin, Doppelklick korrigiert</span>
                <div className="words">
                  {ctx.words.map((w, i) => {
                    const inside = w.t1 > main.start && w.t0 < main.end;
                    const cur = now >= w.t0 && now < w.t1;
                    return (
                      <button key={i} className={`w${inside ? ' in' : ''}${cur ? ' now' : ''}${w.speaker !== mainSpeaker ? ' guest' : ''}`}
                        onClick={() => seek(w.t0)}
                        onDoubleClick={() => { const t = prompt('Wort korrigieren (leer = entfernen)', edits[i] ?? w.text); if (t !== null) setEdits({ ...edits, [i]: t }); }}>
                        {edits[i] ?? w.text}
                      </button>
                    );
                  })}
                </div>
              </section>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

function Trim({ ctx, main, cold, now, onMain, onSeek }: {
  ctx: { t0: number; t1: number; signals: Signal[] }; main: Range; cold: Range | null; now: number;
  onMain: (r: Range) => void; onSeek: (t: number) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const span = ctx.t1 - ctx.t0;
  const pct = (t: number) => `${((t - ctx.t0) / span) * 100}%`;
  const drag = useRef<'l' | 'r' | 'm' | null>(null);
  const grab = useRef(0);

  const timeAt = (x: number) => {
    const r = ref.current!.getBoundingClientRect();
    return ctx.t0 + Math.min(1, Math.max(0, (x - r.left) / r.width)) * span;
  };
  const move = (e: PointerEvent) => {
    if (!drag.current) return;
    const t = timeAt(e.clientX);
    if (drag.current === 'l') onMain({ start: Math.min(t, main.end - 1), end: main.end });
    if (drag.current === 'r') onMain({ start: main.start, end: Math.max(t, main.start + 1) });
    if (drag.current === 'm') {
      const len = main.end - main.start;
      const s = Math.min(Math.max(ctx.t0, t - grab.current), ctx.t1 - len);
      onMain({ start: s, end: s + len });
    }
  };
  const up = () => { drag.current = null; window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
  const start = (kind: 'l' | 'r' | 'm') => (e: React.PointerEvent) => {
    e.stopPropagation();
    drag.current = kind;
    grab.current = timeAt(e.clientX) - main.start;
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  };

  return (
    <div ref={ref} className="trim" onPointerDown={(e) => onSeek(timeAt(e.clientX))} aria-label="Ein- und Ausstieg">
      {ctx.signals.map((s, i) => (
        <span key={i} className={`sig ${s.kind}`} title={`${s.kind} ${s.note}`}
          style={{ left: pct(s.t), height: s.kind.startsWith('loud') ? `${Math.min(100, 30 + s.value * 3)}%` : '40%' }} />
      ))}
      {cold && <div className="sel cold" style={{ left: pct(cold.start), width: `${((cold.end - cold.start) / span) * 100}%` }} />}
      <div className="sel" style={{ left: pct(main.start), width: `${((main.end - main.start) / span) * 100}%` }} onPointerDown={start('m')}>
        <span className="handle l" onPointerDown={start('l')} role="slider" aria-label="Einstieg" aria-valuenow={main.start} />
        <span className="handle r" onPointerDown={start('r')} role="slider" aria-label="Ausstieg" aria-valuenow={main.end} />
      </div>
      <div className="head" style={{ left: pct(now) }} />
    </div>
  );
}

// ---------------------------------------------------------------- Layout-Vorschau
// Zeigt sofort, wie das 9:16-Bild aussieht (gleiche Ausschnitt-Rechnung wie render/layout.py) und läuft synchron
// zur Quelle. Übernommen wird es erst mit „Speichern & rendern“.
const SPLIT_TOP = 0.4;
const slotOf = (s: Record<string, string>) => ({ facecam: s.facecam || 'facecam', game: s.game || 'game' });

function fitCrop(sw: number, sh: number, roi: number[] | null, aspect: number) {
  const [rx, ry, rw, rh] = roi ?? [0, 0, 1, 1];
  const bx = rx * sw, by = ry * sh, bw = rw * sw, bh = rh * sh;
  let w = bw / bh > aspect ? bh * aspect : bw;
  let h = bw / bh > aspect ? bh : bw / aspect;
  w = Math.min(w, sw); h = Math.min(h, sh);
  if (w / h > aspect) w = h * aspect; else h = w / aspect;
  const x = Math.min(Math.max(0, bx + bw / 2 - w / 2), sw - w);
  const y = Math.min(Math.max(0, by + bh / 2 - h / 2), sh - h);
  return { x, y, w, h };
}

function Panel({ src, roi, w, h, label, master }: { src: string; roi: number[] | null; w: number; h: number; label: string;
  master: React.RefObject<HTMLVideoElement | null> }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [size, setSize] = useState<[number, number]>([1920, 1080]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const m = master.current, v = ref.current;
    if (!m || !v) return;
    const sync = () => {
      if (Math.abs(v.currentTime - m.currentTime) > 0.25) v.currentTime = m.currentTime;
      if (m.paused && !v.paused) v.pause();
      if (!m.paused && v.paused) v.play().catch(() => undefined);
    };
    const evs = ['play', 'pause', 'seeked', 'timeupdate'];
    evs.forEach((e) => m.addEventListener(e, sync));
    sync();
    return () => evs.forEach((e) => m.removeEventListener(e, sync));
  }, [master, src]);
  const c = fitCrop(size[0], size[1], roi, w / h);
  const k = w / c.w;
  return (
    <div className="lp-panel" style={{ width: w, height: h }}>
      <video ref={ref} src={src} muted playsInline preload="auto" onError={() => setFailed(true)}
        onLoadedMetadata={(e) => { setFailed(false); const v = e.currentTarget; if (v.videoWidth) setSize([v.videoWidth, v.videoHeight]); }}
        style={{ width: size[0] * k, height: size[1] * k, left: -c.x * k, top: -c.y * k }} />
      <span className="lp-label">{failed ? `${label} – kein Material` : label}</span>
    </div>
  );
}

function LayoutPreview({ clip, layout, slots, tracks, master, onSlot, dirty }: {
  clip: Clip; layout: Layout; slots: Record<string, string>; tracks: { role: string; name: string }[];
  master: React.RefObject<HTMLVideoElement | null>; onSlot: (slot: string, role: string) => void; dirty: boolean;
}) {
  const W = 180, H = 320, topH = Math.round(H * SPLIT_TOP);
  const sl = slotOf(slots);
  const name = (r: string) => tracks.find((t) => t.role === r)?.name ?? r;
  const has = (r: string) => tracks.some((t) => t.role === r);
  const panels = layout === 'split'
    ? [{ role: sl.facecam, roi: clip.facecam_crop, h: topH }, { role: sl.game, roi: clip.game_crop, h: H - topH }]
    : layout === 'facecam' ? [{ role: sl.facecam, roi: clip.facecam_crop, h: H }] : [{ role: sl.game, roi: clip.game_crop, h: H }];
  const pick = (slot: 'facecam' | 'game', label: string) => (
    <label className="field"><span>{label}</span>
      <select value={sl[slot]} onChange={(e) => onSlot(slot, e.target.value)}>
        {!has(sl[slot]) && <option value={sl[slot]}>{name(sl[slot])} (kein Bild)</option>}
        {tracks.map((t) => <option key={t.role} value={t.role}
          disabled={layout === 'split' && t.role === sl[slot === 'facecam' ? 'game' : 'facecam']}>{t.name}</option>)}
      </select></label>
  );
  return (
    <div className="lp">
      <div className="lp-frame" style={{ width: W, height: H }} aria-label="Layout-Vorschau">
        {panels.map((p, i) => <Panel key={`${i}-${p.role}`} src={sourceVideo(clip, p.role)} roi={p.roi} w={W} h={p.h} label={name(p.role)} master={master} />)}
      </div>
      <div className="list grow" style={{ gap: 8 }}>
        {layout !== 'game' && pick('facecam', layout === 'split' ? 'Bild oben' : 'Bild')}
        {layout !== 'facecam' && pick('game', layout === 'split' ? 'Bild unten' : 'Bild')}
        <span className="hint">Vorschau läuft mit der Quelle mit. {dirty
          ? <b style={{ color: 'var(--primary)' }}>Geändert – mit „Speichern & rendern“ übernehmen.</b>
          : 'Entspricht dem gerenderten Clip.'}</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Untertitel-Zeilen
// Gleiche Aufteilung wie render/captions.py (group): höchstens 3 Wörter, max. Zeichen, neue Zeile bei Pause,
// Sprecherwechsel oder Satzende. Reihenfolge wie im fertigen Clip (Cold Open zuerst).
interface CapLine { idx: number[]; text: string; t0: number; at: number; speaker: string; edited: boolean }

function captionLines(words: CaptionWord[], edits: Record<number, string>, ranges: Range[], maxChars: number): CapLine[] {
  const placed: { i: number; text: string; t0: number; t1: number; at: number; speaker: string }[] = [];
  let offset = 0;
  for (const r of ranges) {
    words.forEach((w, i) => {
      const text = (edits[i] ?? w.text).trim();
      if (!text || w.t1 <= r.start || w.t0 >= r.end) return;
      placed.push({ i, text, t0: w.t0, t1: w.t1, at: Math.max(w.t0, r.start) - r.start + offset, speaker: w.speaker });
    });
    offset += r.end - r.start;
  }
  placed.sort((a, b) => a.at - b.at);
  const out: CapLine[] = [];
  let cur: typeof placed = [];
  const flush = () => {
    if (!cur.length) return;
    out.push({ idx: cur.map((w) => w.i), text: cur.map((w) => w.text).join(' '), t0: cur[0].t0, at: cur[0].at,
      speaker: cur[0].speaker, edited: cur.some((w) => w.i in edits) });
    cur = [];
  };
  for (const w of placed) {
    if (cur.length) {
      const last = cur[cur.length - 1];
      const tooLong = [...cur, w].map((x) => x.text).join(' ').length > maxChars;
      if (cur.length >= 3 || tooLong || w.t0 - last.t1 > 0.6 || w.speaker !== last.speaker || /[.!?]$/.test(last.text)) flush();
    }
    cur.push(w);
  }
  flush();
  return out;
}
