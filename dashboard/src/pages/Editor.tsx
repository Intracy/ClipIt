// Schnell-Editor (MacBook): Ein-/Ausstieg, Cold Open, Layout, Titel, Hook und Untertitel.
// Änderungen landen im Rezept, der Director rendert neu. Für Feinschnitt: „In Resolve öffnen“.
import { useEffect, useMemo, useRef, useState } from 'react';
import { api, clipVideo, fmtDur, sourceVideo, type CaptionWord, type Clip, type Layout, type Range, type Signal, type Word } from '../api';
import { TopBar } from '../App';
import { go, useLive, useSnack } from '../store';

const MAX = 60;

export function EditorPage({ id }: { id?: string }) {
  const snack = useSnack();
  const mainSpeaker = useLive().status?.main_speaker ?? 'Tobias';
  const [clip, setClip] = useState<Clip | null>(null);
  const [ctx, setCtx] = useState<{ t0: number; t1: number; words: Word[]; signals: Signal[] } | null>(null);
  const [main, setMain] = useState<Range | null>(null);
  const [cold, setCold] = useState<Range | null>(null);
  const [layout, setLayout] = useState<Layout>('split');
  const [title, setTitle] = useState('');
  const [hook, setHook] = useState('');
  const [captionsOn, setCaptionsOn] = useState(true);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [now, setNow] = useState(0);
  const [busy, setBusy] = useState(false);
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    if (!id) return;
    api.clip(id).then((c) => {
      setClip(c); setMain(c.main); setCold(c.cold_open); setLayout(c.layout); setTitle(c.title); setHook(c.hook_text);
      setCaptionsOn(c.captions_enabled);
    }).catch((e) => snack((e as Error).message, true));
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

  const captions: CaptionWord[] = useMemo(() => {
    if (!ctx || !main) return [];
    const spans = [main, ...(cold ? [cold] : [])];
    return ctx.words
      .map((w, i) => ({ ...w, text: edits[i] ?? w.text }))
      .filter((w) => w.text.trim() && spans.some((s) => w.t1 > s.start && w.t0 < s.end))
      .map(({ t0, t1, text, speaker }) => ({ t0, t1, text, speaker }));
  }, [ctx, main, cold, edits]);

  const save = async () => {
    if (!clip || !main) return;
    setBusy(true);
    try {
      const changes: Partial<Clip> = { main, cold_open: cold, layout, title, hook_text: hook, captions_enabled: captionsOn };
      if (Object.keys(edits).length || ctx) changes.captions = captions;
      const c = await api.update(clip.id, changes);
      setClip(c); snack('Gespeichert – wird neu gerendert');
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
              <label className="field"><span>Titel</span><input value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} /></label>
              <label className="field"><span>Hook-Einblendung (erste 2,5 s)</span><input value={hook} maxLength={60} onChange={(e) => setHook(e.target.value)} /></label>
              <label className="switch"><input type="checkbox" checked={captionsOn} onChange={(e) => setCaptionsOn(e.target.checked)} />Untertitel einblenden</label>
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
