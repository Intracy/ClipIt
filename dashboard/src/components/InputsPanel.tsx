// ISO-Eingänge im Live-Reiter: Vorschaubild, Pegel (L/R mit Spitze) und alle Kennzahlen je Spur.
import { useEffect, useState } from 'react';
import type { InputState, LevelState } from '../api';
import { useLevels, useLive } from '../store';

const ROLE: Record<string, { label: string; icon: string }> = {
  facecam: { label: 'Facecam', icon: 'video_camera_front' },
  game: { label: 'Game', icon: 'stadia_controller' },
  guests: { label: 'Gäste (Discord)', icon: 'groups' },
};

// Pegelzonen in dBFS – dieselben Werte in Balken und Legende
const MIN_DB = -60;
const ZONES = [
  { from: -60, to: -20, cls: 'z-low', label: 'Leise', text: 'Hintergrund, Pausen' },
  { from: -20, to: -9, cls: 'z-ok', label: 'Zielbereich', text: 'Sprache und Spiel pendeln hier' },
  { from: -9, to: -3, cls: 'z-loud', label: 'Laut', text: 'nur kurze Spitzen' },
  { from: -3, to: 0, cls: 'z-hot', label: 'Übersteuert', text: 'Pegel in OBS senken' },
];
const TICKS = [-60, -40, -30, -20, -12, -9, -6, -3, 0];
const num = (db: number) => Math.max(0, Math.min(100, ((db - MIN_DB) / -MIN_DB) * 100));
const pct = (db: number) => `${num(db)}%`;
const clip = (db: number) => ({ clipPath: `inset(0 ${100 - num(db)}% 0 0)` }); // Farbverlauf bleibt an der Skala

function useWatch() {
  // Solange die Live-Ansicht sichtbar ist, Vorschau und Pegel auf dem Mac Mini laufen lassen
  useEffect(() => {
    const ping = () => { if (document.visibilityState === 'visible') fetch('/api/inputs/watch', { method: 'POST' }).catch(() => undefined); };
    ping();
    const t = setInterval(ping, 10000);
    document.addEventListener('visibilitychange', ping);
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', ping); };
  }, []);
}

function MeterBar({ rms, peak, hold }: { rms: number; peak: number; hold: number }) {
  return (
    <div className="lvl-bar">
      <div className="lvl-zones">{ZONES.map((z) => <span key={z.cls} className={z.cls} style={{ left: pct(z.from), width: `calc(${pct(z.to)} - ${pct(z.from)})` }} />)}</div>
      <div className="lvl-peak" style={clip(peak)} />
      <div className="lvl-rms" style={clip(rms)} />
      {hold > MIN_DB && <div className={`lvl-hold ${hold > -3 ? 'hot' : hold > -9 ? 'loud' : ''}`} style={{ left: pct(hold) }} />}
    </div>
  );
}

export function LevelMeter({ lv, live }: { lv?: LevelState; live: boolean }) {
  const rms = lv?.rms ?? [MIN_DB, MIN_DB];
  const peak = lv?.peak ?? [MIN_DB, MIN_DB];
  const hold = lv?.hold ?? [MIN_DB, MIN_DB];
  const maxHold = Math.max(...hold);
  return (
    <div className={`lvl${live ? '' : ' off'}`} role="meter" aria-label="Audiopegel" aria-valuemin={MIN_DB} aria-valuemax={0} aria-valuenow={Math.round(Math.max(...rms))}>
      <div className="lvl-row"><span className="lvl-ch">L</span><MeterBar rms={rms[0]} peak={peak[0]} hold={hold[0]} /></div>
      <div className="lvl-row"><span className="lvl-ch">R</span><MeterBar rms={rms[1]} peak={peak[1]} hold={hold[1]} /></div>
      <div className="lvl-row"><span className="lvl-ch" />
        <div className="lvl-scale">{TICKS.map((t) => <span key={t} className={[-9, -3, -30].includes(t) ? 'minor' : ''} style={{ left: pct(t) }}>{t}</span>)}</div>
      </div>
      <div className="lvl-read mono">
        <span>Mittel {live && lv ? `${Math.max(...rms).toFixed(0)} dB` : '–'}</span>
        <span>Spitze {live && lv ? `${maxHold.toFixed(0)} dB` : '–'}</span>
        <span className={`clip${lv?.clip ? ' on' : ''}`}>CLIP</span>
      </div>
    </div>
  );
}

function fmtSince(iso?: string | null) {
  if (!iso) return '–';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '–';
  const min = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  return `${d.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })} (${min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`})`;
}

const audioName = (c?: string) => (c === 'MPEG-4 Audio' ? 'AAC' : c ?? '');

function InputCard({ inp, lv }: { inp: InputState; lv?: LevelState }) {
  const meta = ROLE[inp.role] ?? { label: inp.name ?? inp.role, icon: inp.audio_only ? 'mic' : 'videocam' };
  const audioOnly = !!inp.audio_only;
  // Flüssige Vorschau: MJPEG-Strom (~10 Bilder/s), den das <img> selbst abspielt. Erst einblenden, wenn das
  // erste Bild da ist; bei Abbruch (Neustart, Netz) nach kurzer Pause neu verbinden.
  const [shown, setShown] = useState(false);
  const [conn, setConn] = useState(0);
  const hasFrame = (lv?.frame ?? 0) > 0;
  const src = inp.ready && hasFrame && !audioOnly ? `/api/inputs/${inp.role}/live.mjpg?c=${conn}&s=${encodeURIComponent(inp.since ?? '')}` : null;
  useEffect(() => { if (!src) setShown(false); }, [src]);
  const retry = () => { setShown(false); setTimeout(() => setConn((c) => c + 1), 2000); };

  const v = inp.video ?? {};
  const a = inp.audio ?? {};
  const rows: [string, string, string?][] = [
    ['Video', v.codec ? `${v.codec}${v.profile ? ` ${v.profile}` : ''}${v.level ? ` ${v.level}` : ''}` : '–'],
    ['Auflösung', v.width ? `${v.width}×${v.height}${v.fps ? ` · ${v.fps.toFixed(v.fps % 1 ? 2 : 0)} fps` : ''}` : '–'],
    ['Audio', a.codec ? `${audioName(a.codec)}${a.sample_rate ? ` · ${a.sample_rate / 1000} kHz` : ''}${a.channels ? ` · ${a.channels === 2 ? 'Stereo' : a.channels === 1 ? 'Mono' : `${a.channels} Kanäle`}` : ''}` : '–'],
    ['Datenrate', inp.ready && inp.kbps != null ? `${(inp.kbps / 1000).toFixed(1)} Mbit/s` : '–'],
    ['Absender', inp.sender ? `${inp.sender}${inp.protocol ? ` · ${inp.protocol}` : ''}` : '–'],
    ['Verbunden seit', inp.ready ? fmtSince(inp.since) : '–'],
    ['Aufnahme', inp.recording ? `läuft${inp.segment_age != null ? ` · Segment vor ${inp.segment_age.toFixed(0)} s` : ''}` : 'gestoppt', inp.recording ? 'ok' : undefined],
    ['Sync-Versatz', inp.offset_ms != null ? `${inp.offset_ms > 0 ? '+' : ''}${inp.offset_ms} ms` : inp.role === 'facecam' ? 'Referenz' : '–'],
    ['Fehlerhafte Frames', inp.frames_error != null ? String(inp.frames_error) : '–', inp.frames_error ? 'bad' : undefined],
  ];

  return (
    <article className={`input-card${inp.ready ? ' on' : ''}`} aria-label={`${meta.label}: ${inp.ready ? 'empfangen' : 'kein Signal'}`}>
      <div className="input-preview">
        {src && <img src={src} alt={`Live-Bild ${meta.label}`} onLoad={() => setShown(true)} onError={retry}
          style={shown ? undefined : { visibility: 'hidden' }} decoding="async" />}
        {audioOnly && inp.ready ? (
          <div className="input-nosignal input-audio">
            <span className="ms" aria-hidden>graphic_eq</span>
            <span>Audio-ISO – nur Ton</span>
            <span className="small muted">Pegel unten</span>
          </div>
        ) : src && shown ? null : (
          <div className="input-nosignal">
            <span className="ms" aria-hidden>{inp.ready ? 'hourglass_top' : 'videocam_off'}</span>
            <span>{inp.ready ? (inp.preview ? 'Bild kommt …' : 'Vorschau startet …') : 'Kein Signal – wartet auf OBS'}</span>
            {inp.preview_error && <span className="small muted">{inp.preview_error}</span>}
          </div>
        )}
        <span className={`tag pos-tl ${inp.ready ? 'live-tag' : ''}`}><span className="ms" style={{ fontSize: 14 }}>{meta.icon}</span>{meta.label}</span>
        <span className="tag pos-tr">{inp.ready ? (inp.recording ? <><span className="rec-dot" />REC</> : 'LIVE') : 'OFFLINE'}</span>
        {inp.ready && v.width && !audioOnly && <span className="tag pos-bl mono">{v.width}×{v.height}{v.fps ? ` · ${Math.round(v.fps)}` : ''}</span>}
        {inp.ready && inp.kbps != null && <span className="tag pos-br mono">{(inp.kbps / 1000).toFixed(1)} Mbit/s</span>}
      </div>
      <LevelMeter lv={lv} live={inp.ready && !!lv} />
      <dl className="input-stats">
        {rows.map(([k, val, tone]) => <div key={k}><dt>{k}</dt><dd className={tone ?? ''}>{val}</dd></div>)}
      </dl>
    </article>
  );
}

export function InputsPanel() {
  useWatch();
  const { status } = useLive();
  const levels = useLevels();
  const inputs = status?.inputs ?? [];
  const ready = inputs.filter((i) => i.ready).length;
  return (
    <section className="card inputs-panel" aria-label="ISO-Eingänge">
      <div className="row">
        <span className="ms" style={{ color: 'var(--primary)' }}>input</span>
        <h2 className="grow" style={{ fontSize: 18 }}>Eingänge <span className="muted small">{ready}/{inputs.length || 3} empfangen</span></h2>
        <span className="small muted">Transkript-Verzögerung: {status?.transcript_lag_s != null ? `${status.transcript_lag_s} s` : '–'}</span>
      </div>
      <div className="inputs-grid">
        {(inputs.length ? inputs : ['facecam', 'game', 'guests'].map((r) => ({ role: r, path: r, ready: false }) as InputState))
          .map((i) => <InputCard key={i.role} inp={i} lv={levels[i.role]} />)}
      </div>
      <div className="lvl-legend" aria-label="Legende Pegel">
        {ZONES.map((z) => (
          <span key={z.cls}><i className={z.cls} /> <b>{z.from} … {z.to} dB</b> {z.label} – {z.text}</span>
        ))}
        <span><i className="legend-hold" /> Strich = Spitze der letzten 1,5 s · heller Balken = Spitzenpegel, kräftiger Balken = Mittelwert (RMS) · <b>CLIP</b> leuchtet bei 0 dBFS</span>
      </div>
    </section>
  );
}
