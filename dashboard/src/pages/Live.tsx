import { useEffect, useState } from 'react';
import type { StatusData } from '../api';
import { api, fmtClock } from '../api';
import { TopBar } from '../App';
import { go, useLive, useSnack } from '../store';
import { ConnectionBar } from '../components/ConnectionBar';
import { InputsPanel } from '../components/InputsPanel';

const MOOD: Record<string, string> = { laugh: '😂 Lachen', hype: '🔥 Wow', tension: '😬 Spannung', fail: '💀 Fail' };

const STAGES = ['Aufnahme', 'Transkript', 'Highlight-Suche', 'Render', 'Review'];

function Meter({ value, warn = 70, crit = 90 }: { value: number; warn?: number; crit?: number }) {
  const cls = value >= crit ? 'crit' : value >= warn ? 'hot' : '';
  return (
    <div className={`meter ${cls}`} role="meter" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

function Tile({ icon, label, children, big }: { icon: string; label: string; children: React.ReactNode; big?: boolean }) {
  return (
    <section className={`tile${big ? ' big' : ''}`}>
      <div className="tile-head"><span className="ms" aria-hidden>{icon}</span><span className="label">{label}</span></div>
      {children}
    </section>
  );
}

// Rückstand des Live-Transkripts zum Live-Bild: Ampel, Zeitleiste der letzten 2 Minuten und Details je Spur.
const LAG_WINDOW = 120;
const TRACK_NAME: Record<string, string> = { facecam: 'Facecam', guests: 'Gäste' };
const fmtLag = (s: number) => (s < 90 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, '0')} s`);

function TranscriptLag({ s }: { s: StatusData | null }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 500); return () => clearInterval(t); }, []);
  const tr = s?.transcript;
  if (!s?.stream || !tr || tr.lag_s == null) {
    return <div className="tx-lag off"><span className="tx-dot" /><span>Kein Live-Signal – Rückstand wird gemessen, sobald Spuren ankommen</span></div>;
  }
  // Zwischen zwei Statusmeldungen (alle 2 s) weiterlaufen lassen; jedes fertige Segment setzt ihn wieder zurück
  const lag = Math.max(0, tr.lag_s + Math.max(0, now - s.t));
  const min = tr.segment_s;
  const tone = lag > 60 ? 'crit' : lag > min * 3 ? 'warn' : 'ok';
  const text = tone === 'ok' ? 'Aktuell' : tone === 'warn' ? 'Leicht verzögert' : 'Hängt hinterher';
  const pos = Math.max(0, Math.min(100, 100 - (lag / LAG_WINDOW) * 100));
  const tracks = Object.entries(tr.tracks);
  return (
    <div className={`tx-lag ${tone}`} role="status" aria-label={`Transkript ${fmtLag(lag)} hinter dem Live-Bild`}>
      <div className="tx-lag-head">
        <span className="tx-dot" />
        <span className="tx-lag-state">{text}</span>
        <span className="tx-lag-val mono">{fmtLag(lag)} hinter Live</span>
      </div>
      <div className="tx-lag-bar" title={`Untergrenze ${min} s: MediaMTX schreibt ${min}-s-Segmente, erst danach transkribiert Whisper`}>
        <div className="tx-lag-min" style={{ left: `${100 - (min / LAG_WINDOW) * 100}%` }} />
        <div className="tx-lag-fill" style={{ width: `${pos}%` }} />
        <span className="tx-lag-live">LIVE</span>
      </div>
      <div className="tx-lag-scale mono"><span>−2 min</span><span>−1 min</span><span>jetzt</span></div>
      <div className="tx-lag-meta small muted">
        {tracks.map(([k, v]) => <span key={k}>{TRACK_NAME[k] ?? k} {v.lag_s != null ? fmtLag(Math.max(0, v.lag_s + Math.max(0, now - s.t))) : '–'}</span>)}
        <span>{tr.waiting ? `${tr.waiting} Segment${tr.waiting === 1 ? '' : 'e'} in Warteschlange` : 'keine Warteschlange'}</span>
        {tr.last_word_s != null && <span>letztes Wort vor {fmtLag(tr.last_word_s + Math.max(0, now - s.t))}</span>}
      </div>
    </div>
  );
}

// Wörter zu Zeilen pro Sprecher zusammenfassen (neue Zeile bei Sprecherwechsel oder Pause > 1,2 s)
function transcriptLines(words: { t0: number; t1: number; text: string; speaker: string }[]) {
  const lines: { t: number; speaker: string; text: string; end: number }[] = [];
  for (const w of words) {
    const last = lines[lines.length - 1];
    if (last && last.speaker === w.speaker && w.t0 - last.end < 1.2 && last.text.length < 90) {
      last.text += ` ${w.text}`; last.end = w.t1;
    } else lines.push({ t: w.t0, speaker: w.speaker, text: w.text, end: w.t1 });
  }
  return lines;
}

export function LivePage() {
  const { status: s, events, words, connected } = useLive();
  const snack = useSnack();
  const [busy, setBusy] = useState(false);
  const live = !!s?.stream && !s.stream.ended;

  const clipNow = async () => {
    setBusy(true);
    try { await api.trigger(); snack('Moment markiert – Clip folgt in ca. 1 Minute'); }
    catch (e) { snack((e as Error).message, true); }
    finally { setBusy(false); }
  };

  const sys = s?.system;
  const stageIdx = s ? (s.render_queue > 0 ? 3 : s.stage === 'Highlight-Suche' ? 2 : live ? 1 : s.review_open ? 4 : -1) : -1;
  const uptime = s?.stream ? Math.max(0, (s.t - s.stream.started) / 60) : 0;

  return (
    <>
      <TopBar title="Live">
        {live ? <span className="live-badge"><span className="dot" />LIVE · {Math.floor(uptime / 60)}:{String(Math.floor(uptime % 60)).padStart(2, '0')} h</span>
          : <span className="idle-badge">{connected ? (s?.stage ?? 'Bereit').toUpperCase() : 'OFFLINE'}</span>}
        <button className="btn clip-now" onClick={clipNow} disabled={!live || busy}>
          <span className="ms">content_cut</span>Clip jetzt
        </button>
      </TopBar>
      <div className="page">
        <ConnectionBar compact />
        <div className="pipeline" aria-label="Pipeline">
          {STAGES.map((st, i) => (
            <span key={st} className={`step${i === stageIdx ? ' on' : ''}`}>
              <span className="ms" style={{ fontSize: 18 }} aria-hidden>{['radio_button_checked', 'subtitles', 'auto_awesome', 'movie', 'rate_review'][i]}</span>{st}
            </span>
          ))}
        </div>

        <InputsPanel />

        <div className="tiles">
          <Tile icon="stadia_controller" label="Stream" big>
            <div className="tile-val" style={{ fontSize: 22 }}>{s?.stream?.game || (live ? 'Kategorie unbekannt' : 'Kein Stream aktiv')}</div>
            <div className="row small muted">
              {s?.stream && <span className="tag">{s.stream.id}</span>}
              {s?.stream && <span className="tag">Preset {s.stream.preset}</span>}
              <span className={`tag`} style={{ color: s?.obs ? 'var(--ok)' : undefined }}>OBS {s?.obs ? 'verbunden' : 'aus'}</span>
              <span className="tag" style={{ color: s?.twitch ? 'var(--ok)' : undefined }}>Twitch {s?.twitch ? 'verbunden' : 'aus'}</span>
            </div>
          </Tile>
          <Tile icon="rate_review" label="Zum Review">
            <div className="tile-val">{s?.review_open ?? '–'}</div>
            <button className="btn tonal" onClick={() => go('review')} disabled={!s?.review_open}>Ansehen</button>
          </Tile>
          <Tile icon="movie" label="Clips heute">
            <div className="tile-val">{s ? Object.values(s.clips).reduce((a, b) => a + b, 0) : '–'}
              <small>{s ? `${s.clips.approved ?? 0} frei` : ''}</small></div>
            <div className="small muted">Render-Warteschlange: {s?.render_queue ?? 0} · Momente offen: {s?.moments_waiting ?? 0}</div>
          </Tile>

          <Tile icon="forum" label="Chat">
            <div className="tile-val">{s?.chat ? Math.round(s.chat.rate) : '–'}<small>/min · {s?.chat ? `${s.chat.ratio}× üblich` : ''}</small></div>
            <Meter value={s?.chat ? Math.min(100, (s.chat.ratio / 3) * 100) : 0} warn={66} crit={100} />
            <div className="row small">
              {s?.chat && Object.entries(s.chat.moods).map(([m, n]) => <span key={m} className="tag">{MOOD[m] ?? m} {n}</span>)}
              {s?.chat?.top.slice(0, 2).map((e) => <span key={e} className="tag">{e}</span>)}
              {!s?.chat && <span className="muted">Twitch-Chat nicht verbunden</span>}
            </div>
          </Tile>
          <Tile icon="memory" label="CPU">
            <div className="tile-val">{sys ? Math.round(sys.cpu) : '–'}<small>%</small></div>
            <Meter value={sys?.cpu ?? 0} />
          </Tile>
          <Tile icon="developer_board" label="GPU">
            <div className="tile-val">{sys?.gpu != null ? Math.round(sys.gpu) : '–'}<small>%{sys?.temp ? ` · ${Math.round(sys.temp)} °C` : ''}</small></div>
            <Meter value={sys?.gpu ?? 0} />
          </Tile>
          <Tile icon="memory_alt" label="RAM">
            <div className="tile-val">{sys ? sys.ram_used_gb : '–'}<small>/ {sys?.ram_total_gb ?? '–'} GB</small></div>
            <Meter value={sys?.ram ?? 0} warn={80} crit={92} />
          </Tile>
          <Tile icon="hard_drive" label="SSD">
            <div className="tile-val">{sys?.disk.free_gb ?? '–'}<small>GB frei</small></div>
            <Meter value={sys?.disk.percent ?? 0} warn={75} crit={90} />
            <div className="small muted">≈ {sys?.disk.free_gb ? Math.floor(sys.disk.free_gb / 30) : '–'} h Aufnahme</div>
          </Tile>
          <Tile icon="lan" label="Netzwerk">
            <div className="tile-val">{sys ? Math.round(sys.net_in_mbit) : '–'}<small>Mbit/s rein</small></div>
            <Meter value={((sys?.net_in_mbit ?? 0) / 2500) * 100} />
            <div className="small muted">raus {sys ? Math.round(sys.net_out_mbit) : '–'} Mbit/s · 2,5 GbE</div>
          </Tile>
          <Tile icon="payments" label="Claude heute">
            <div className="tile-val">{s ? s.cost_today_usd.toFixed(2) : '–'}<small>$ / {s?.budget_usd ?? '–'}</small></div>
            <Meter value={s && s.budget_usd ? (s.cost_today_usd / s.budget_usd) * 100 : 0} />
          </Tile>

          <Tile icon="pending_actions" label="Aufgaben" big>
            {(s?.jobs.length ?? 0) === 0 && <div className="small muted">Nichts in Arbeit.</div>}
            {s?.jobs.slice(0, 5).map((j) => (
              <div key={j.id} className="list">
                <div className="row small"><span className="grow">{j.label}</span><span className="tag">{j.kind}</span></div>
                <Meter value={j.progress * 100} warn={101} crit={101} />
              </div>
            ))}
          </Tile>
        </div>

        <div className="grid-2">
          <section className="card">
            <span className="label">Live-Transkript</span>
            <TranscriptLag s={s} />
            <div className="ticker" aria-live="off">
              {transcriptLines(words).reverse().slice(0, 8).map((l) => (
                <div key={l.t}><span className={`spk${l.speaker !== (s?.main_speaker ?? 'Tobias') ? ' guest' : ''}`}>{l.speaker}</span>{l.text}</div>
              ))}
              {words.length === 0 && <div className="muted">Noch kein Text.</div>}
            </div>
          </section>
          <section className="card">
            <span className="label">Protokoll</span>
            <div className="log">
              {events.slice(0, 40).map((e, i) => (
                <div key={e.id ?? `${e.t}-${i}`} className="row">
                  <span className="mono">{fmtClock(e.t)}</span>
                  <span className={e.level === 'warn' ? 'warn' : ''}>{e.text}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </>
  );
}
