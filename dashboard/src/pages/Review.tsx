import { useEffect, useState } from 'react';
import { api, scoreStyle, clipThumb, clipVideo, dur, fmtDur, SOURCE_LABEL, STATUS_LABEL, type Clip, type Status } from '../api';
import { TopBar } from '../App';
import { go, useAsync, useLive, useSnack } from '../store';

const FILTERS: { label: string; status: Status[] }[] = [
  { label: 'Zum Review', status: ['ready'] },
  { label: 'In Arbeit', status: ['pending', 'rendering', 'failed'] },
  { label: 'Freigegeben', status: ['approved', 'published'] },
  { label: 'Abgelehnt', status: ['rejected'] },
];

export const REJECT_REASONS = ['Langweilig', 'Zu lang', 'Ohne Kontext unverständlich', 'Falscher Ausschnitt', 'Privates im Bild', 'Doppelt'];

export function ClipCard({ c, onOpen }: { c: Clip; onOpen: () => void }) {
  const src = SOURCE_LABEL[c.source];
  const warn = (c.qa.warnings?.length ?? 0) + (c.qa.issues?.length ?? 0);
  return (
    <button className="clip" onClick={onOpen} aria-label={`${c.title || 'Clip'} öffnen`}>
      <div className="thumb">
        {c.thumbnail ? <img src={clipThumb(c)} alt="" loading="lazy" /> : c.status === 'failed'
          ? <span className="ms" style={{ fontSize: 40, color: 'var(--error)' }}>error</span> : <div className="spinner" />}
        {c.source === 'auto' || c.source === 'final'
          ? <span className="tag pos-tl" style={scoreStyle(c.score)}>{c.score}</span>
          : <span className="tag pos-tl score">★</span>}
        <span className="tag pos-tr"><span className="ms" style={{ fontSize: 14 }}>{src.icon}</span></span>
        <span className="tag pos-br">{fmtDur(dur(c))}</span>
        {warn > 0 && <span className="tag pos-bl" style={{ color: 'var(--warn)' }}><span className="ms" style={{ fontSize: 14 }}>warning</span>{warn}</span>}
      </div>
      <div className="clip-body">
        <div className="clip-title">{c.title || 'Ohne Titel'}</div>
        <div className="clip-meta"><span>{STATUS_LABEL[c.status]}</span>·<span>{c.stream_id.slice(5, 10).replace('-', '.')}</span>
          {c.version > 1 && <>·<span>v{c.version}</span></>}</div>
      </div>
    </button>
  );
}

export function ReviewPage() {
  const [f, setF] = useState(0);
  const { clipVersion } = useLive();
  const [clips, , reload] = useAsync(() => api.clips({ status: FILTERS[f].status }), [f]);
  const [open, setOpen] = useState<Clip | null>(null);
  useEffect(() => { reload(); }, [clipVersion]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <TopBar title="Review">
        <div className="segmented" role="tablist">
          {FILTERS.map((x, i) => <button key={x.label} role="tab" aria-selected={i === f} className={i === f ? 'on' : ''} onClick={() => setF(i)}>{x.label}</button>)}
        </div>
        <a className="btn tonal hide-compact" href="#/feed"><span className="ms">swipe_vertical</span>Feed</a>
      </TopBar>
      <div className="page">
        {clips && clips.length === 0 && (
          <div className="empty"><span className="ms" style={{ fontSize: 40 }}>movie</span>Keine Clips in dieser Ansicht.</div>
        )}
        <div className="clips">
          {clips?.map((c) => <ClipCard key={c.id} c={c} onOpen={() => setOpen(c)} />)}
        </div>
      </div>
      {open && <ClipDialog clip={open} onClose={() => { setOpen(null); reload(); }} />}
    </>
  );
}

// Begründung ohne interne Kennungen; Twitch-Clip-Links werden klickbar
function Reason({ text }: { text: string }) {
  const clean = text.replace(/\s*twitch-clip:\S+/g, '').replace(/\s{2,}/g, ' ').trim();
  const parts = clean.split(/(https:\/\/\S+)/g);
  return (
    <div className="muted">
      {parts.map((p, i) => (p.startsWith('https://')
        ? <a key={i} href={p} target="_blank" rel="noreferrer">Original auf Twitch</a>
        : <span key={i}>{p}</span>))}
    </div>
  );
}

export function ClipDialog({ clip, onClose }: { clip: Clip; onClose: () => void }) {
  const snack = useSnack();
  const [c, setC] = useState(clip);
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
      if (busy || rejecting || (e.target as HTMLElement).tagName === 'INPUT') return;
      if (e.key === 'a' && c.status === 'ready') approve();
      if (e.key === 'r') setRejecting(true);
      if (e.key === 'e') go(`edit/${c.id}`);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const run = async (fn: () => Promise<Clip | unknown>, msg: string) => {
    setBusy(true);
    try { const r = await fn(); if (r && typeof r === 'object' && 'id' in r) setC(r as Clip); snack(msg); return true; }
    catch (e) { snack((e as Error).message, true); return false; }
    finally { setBusy(false); }
  };
  const approve = async () => { if (await run(() => api.approve(c.id), 'Freigegeben – liegt in „Bereit zum Posten“')) onClose(); };
  const reject = async (reason: string) => { if (await run(() => api.reject(c.id, reason), 'Abgelehnt')) onClose(); };

  return (
    <div className="scrim" onClick={onClose}>
      <div className="dialog wide" role="dialog" aria-modal="true" aria-label={c.title} onClick={(e) => e.stopPropagation()}>
        <div className="detail">
          {c.output ? <video className="vid" src={clipVideo(c)} controls autoPlay playsInline /> : <div className="vid" />}
          <div className="list" style={{ gap: 16 }}>
            <div className="row"><h2 className="grow">{c.title || 'Ohne Titel'}</h2><button className="icon-btn" onClick={onClose} aria-label="Schließen"><span className="ms">close</span></button></div>
            <div className="row small">
              <span className="tag">{SOURCE_LABEL[c.source].label}</span>
              <span className="tag">Score {c.score}</span>
              <span className="tag">{fmtDur(dur(c))}</span>
              <span className="tag">{c.layout === 'split' ? 'Facecam + Game' : c.layout === 'facecam' ? 'Nur Facecam' : 'Nur Game'}</span>
              {c.cold_open && <span className="tag">Cold Open</span>}
              {c.edited_in_resolve && <span className="tag">In Resolve geöffnet</span>}
              {c.qa.lufs != null && <span className="tag">{c.qa.lufs.toFixed(1)} LUFS</span>}
            </div>
            {c.hook_text && <div><span className="label">Hook</span><div>{c.hook_text}</div></div>}
            {c.reason && <div><span className="label">Warum dieser Clip</span><Reason text={c.reason} /></div>}
            {((c.qa.issues?.length ?? 0) + (c.qa.warnings?.length ?? 0)) > 0 && (
              <div className="warnings">
                {c.qa.issues?.map((w) => <div key={w} className="issue"><span className="ms">error</span>{w}</div>)}
                {c.qa.warnings?.map((w) => <div key={w}><span className="ms">warning</span>{w}</div>)}
              </div>
            )}
            {!rejecting ? (
              <div className="row">
                <button className="btn" onClick={approve} disabled={busy || c.status !== 'ready'}><span className="ms">check</span>Freigeben <span className="kbd">A</span></button>
                <button className="btn danger" onClick={() => setRejecting(true)} disabled={busy}><span className="ms">close</span>Ablehnen <span className="kbd">R</span></button>
                <button className="btn tonal" onClick={() => go(`edit/${c.id}`)}><span className="ms">content_cut</span>Bearbeiten <span className="kbd">E</span></button>
                <button className="btn outlined" disabled={busy} onClick={() => run(() => api.resolve(c.id), 'Timeline in Resolve geöffnet')}>
                  <span className="ms">open_in_new</span>In Resolve öffnen
                </button>
                {c.status === 'failed' && <button className="btn text" onClick={() => run(() => api.rerender(c.id), 'Wird neu gerendert')}>Neu rendern</button>}
              </div>
            ) : (
              <div className="list">
                <span className="label">Grund (hilft der Auswahl beim nächsten Mal)</span>
                <div className="row">
                  {REJECT_REASONS.map((r) => <button key={r} className="chip" onClick={() => reject(r)} disabled={busy}>{r}</button>)}
                  <button className="chip" onClick={() => reject('')} disabled={busy}>Ohne Grund</button>
                  <button className="btn text" onClick={() => setRejecting(false)}>Zurück</button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
