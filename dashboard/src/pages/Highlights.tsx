// Highlights: alle Momente, die Claude im Transkript gefunden hat – auch die, aus denen (noch) kein Clip wurde.
import { useEffect, useMemo, useState } from 'react';
import { api, fmtDur, momentFrame, scoreStyle, SOURCE_LABEL, type Moment } from '../api';
import { TopBar } from '../App';
import { go, useAsync, useLive, useSnack } from '../store';

const FILTERS = [
  { label: 'Alle', test: () => true },
  { label: 'Ohne Clip', test: (m: Moment) => m.status !== 'clip' },
  { label: 'Mit Clip', test: (m: Moment) => m.status === 'clip' },
];

const streamLabel = (s: { id: string; game: string; started: number }) =>
  `${new Date(s.started * 1000).toLocaleString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}${s.game ? ` · ${s.game}` : ''}`;

const fmtOffset = (s: number) => {
  const t = Math.max(0, Math.round(s));
  return `${Math.floor(t / 3600)}:${String(Math.floor((t % 3600) / 60)).padStart(2, '0')}:${String(t % 60).padStart(2, '0')}`;
};

export function HighlightsPage() {
  const snack = useSnack();
  const { momentsVersion, clipVersion } = useLive();
  const [stream, setStream] = useState('');
  const [data, loading, reload] = useAsync(() => api.moments(stream), [stream]);
  const [f, setF] = useState(0);
  const [byScore, setByScore] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  useEffect(() => { reload(); }, [momentsVersion, clipVersion]); // eslint-disable-line react-hooks/exhaustive-deps

  const list = useMemo(() => {
    const out = (data?.moments ?? []).filter(FILTERS[f].test);
    return byScore ? [...out].sort((a, b) => b.score - a.score) : [...out].sort((a, b) => b.start - a.start);
  }, [data, f, byScore]);

  const make = async (m: Moment) => {
    setBusy(m.id);
    try {
      await api.momentClip(m.id);
      snack(`Clip „${m.title || 'Moment'}“ wird gerendert – er erscheint gleich im Review`);
      reload();
    } catch (e) { snack((e as Error).message, true); } finally { setBusy(null); }
  };

  return (
    <>
      <TopBar title="Highlights">
        <div className="segmented" role="group" aria-label="Filter">
          {FILTERS.map((x, i) => <button key={x.label} className={f === i ? 'on' : ''} onClick={() => setF(i)}>{x.label}</button>)}
        </div>
      </TopBar>
      <div className="page">
        <div className="row" style={{ gap: 16, alignItems: 'flex-end' }}>
          <label className="field compact" style={{ minWidth: 260 }}>
            <span>Stream</span>
            <select value={data?.stream ?? stream} onChange={(e) => setStream(e.target.value)}>
              {(data?.streams ?? []).map((s) => <option key={s.id} value={s.id}>{streamLabel(s)} ({s.count})</option>)}
            </select>
          </label>
          <div className="segmented" role="group" aria-label="Sortierung">
            <button className={!byScore ? 'on' : ''} onClick={() => setByScore(false)}><span className="ms">schedule</span>Neueste</button>
            <button className={byScore ? 'on' : ''} onClick={() => setByScore(true)}><span className="ms">star</span>Score</button>
          </div>
          {data?.live && <span className="chip wait"><span className="dot" style={{ color: 'var(--live)' }} />Live · Suche alle paar Minuten</span>}
        </div>
        <p className="muted" style={{ margin: 0 }}>
          Alle Momente, die Claude im Transkript gefunden hat. Nur die mit hohem Score werden automatisch zu Clips –
          alle anderen kannst du hier per Knopfdruck trotzdem clippen.
        </p>

        {!loading && list.length === 0 && (
          <div className="empty">
            <span className="ms" style={{ fontSize: 40 }}>auto_awesome</span>
            {data?.moments.length ? 'Kein Moment passt zu diesem Filter.' : 'Für diesen Stream wurden noch keine Momente gefunden.'}
          </div>
        )}

        <div className="hl-list">
          {list.map((m) => <MomentCard key={m.id} m={m} busy={busy === m.id} onClip={() => make(m)} />)}
        </div>
      </div>
    </>
  );
}

function MomentCard({ m, busy, onClip }: { m: Moment; busy: boolean; onClip: () => void }) {
  const [imgOk, setImgOk] = useState(true);
  const [open, setOpen] = useState(false);
  const src = SOURCE_LABEL[m.source];
  const lines = open ? m.transcript : m.transcript.slice(0, 4);
  return (
    <article className="card hl">
      <div className="hl-shot">
        {imgOk ? <img src={momentFrame(m)} alt={`Standbild: ${m.title}`} loading="lazy" onError={() => setImgOk(false)} />
          : <span className="ms" style={{ fontSize: 36 }} title="Kein Bildmaterial (archiviert oder gelöscht)">hide_image</span>}
        <span className="tag pos-tl" style={scoreStyle(m.score)} title={`Score ${m.score} – ab 60 wird automatisch ein Clip`}>{m.score}</span>
        <span className="tag pos-br">{fmtDur(m.duration)}</span>
      </div>
      <div className="hl-body">
        <div className="row" style={{ justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'nowrap', gap: 12 }}>
          <div style={{ minWidth: 0 }}>
            <h2 className="hl-title">{m.title || 'Ohne Titel'}</h2>
            <div className="hl-meta">
              <span className="mono">{fmtOffset(m.offset)}</span>·
              <span><span className="ms" style={{ fontSize: 14, verticalAlign: -2 }}>{src?.icon}</span> {src?.label ?? m.source}</span>·
              <span>{m.layout === 'facecam' ? 'Nur Facecam' : 'Facecam + Game'}</span>
              {m.cold_open && <>·<span>Cold Open</span></>}
            </div>
          </div>
          {m.status === 'clip' && m.clip_id
            ? <button className="btn tonal" onClick={() => go(`edit/${m.clip_id}`)}><span className="ms">movie</span>Clip öffnen</button>
            : <button className="btn" disabled={busy} onClick={onClip}><span className="ms">content_cut</span>{busy ? 'Wird erstellt …' : 'Clip erstellen'}</button>}
        </div>
        <div className="row" style={{ gap: 8 }}>
          <span className={`chip ${m.status === 'clip' ? 'ok' : 'wait'}`}>{m.status_label}</span>
          {m.hook_text && <span className="chip wait" title="Text-Einblendung am Anfang">„{m.hook_text}“</span>}
        </div>
        {m.reason && <p className="hl-reason">{m.reason}</p>}
        {m.transcript.length > 0 ? (
          <div className="hl-tx">
            {lines.map((l, i) => (
              <p key={i}><span className="mono muted">{l.t.slice(0, 8)}</span> <b>{l.speaker}:</b> {l.text}</p>
            ))}
            {m.transcript.length > 4 && (
              <button className="btn text" onClick={() => setOpen(!open)}>
                {open ? 'Weniger anzeigen' : `Ganzes Transkript (${m.transcript.length} Zeilen)`}
              </button>
            )}
          </div>
        ) : <p className="muted small" style={{ margin: 0 }}>Kein Transkript in diesem Abschnitt.</p>}
      </div>
    </article>
  );
}
