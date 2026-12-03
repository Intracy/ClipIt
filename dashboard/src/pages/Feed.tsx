// iPhone-Review: ein Clip pro Bildschirm. Wischen rechts = freigeben, links = ablehnen, hoch = überspringen.
import { useEffect, useRef, useState } from 'react';
import { api, clipVideo, dur, fmtDur, SOURCE_LABEL, type Clip } from '../api';
import { go, useLive, useSnack } from '../store';
import { REJECT_REASONS } from './Review';

export function FeedPage() {
  const snack = useSnack();
  const { clipVersion } = useLive();
  const [queue, setQueue] = useState<Clip[] | null>(null);
  const [dx, setDx] = useState(0);
  const [dy, setDy] = useState(0);
  const [asking, setAsking] = useState(false);
  const [muted, setMuted] = useState(true);
  const start = useRef<{ x: number; y: number } | null>(null);

  const load = () => api.clips({ status: ['ready'] }).then((cs) => setQueue(cs.sort((a, b) => b.score - a.score))).catch(() => setQueue([]));
  useEffect(() => { load(); }, []);
  useEffect(() => { if (queue && queue.length === 0) load(); }, [clipVersion]); // eslint-disable-line react-hooks/exhaustive-deps

  const c = queue?.[0];
  const next = () => { setQueue((q) => (q ? q.slice(1) : q)); setDx(0); setDy(0); setAsking(false); };

  const approve = async () => {
    if (!c) return;
    try { await api.approve(c.id); snack('Freigegeben'); next(); } catch (e) { snack((e as Error).message, true); setDx(0); }
  };
  const reject = async (reason: string) => {
    if (!c) return;
    try { await api.reject(c.id, reason); snack('Abgelehnt'); next(); } catch (e) { snack((e as Error).message, true); }
  };
  const skip = () => setQueue((q) => (q && q.length > 1 ? [...q.slice(1), q[0]] : q));

  const onDown = (e: React.PointerEvent) => { if (!asking) start.current = { x: e.clientX, y: e.clientY }; };
  const onMove = (e: React.PointerEvent) => {
    if (!start.current) return;
    setDx(e.clientX - start.current.x);
    setDy(Math.min(0, e.clientY - start.current.y));
  };
  const onUp = () => {
    if (!start.current) return;
    start.current = null;
    const w = window.innerWidth * 0.28;
    if (dx > w) { setDx(window.innerWidth); approve(); }
    else if (dx < -w) { setDx(0); setAsking(true); }
    else if (dy < -120) { setDy(0); skip(); }
    else { setDx(0); setDy(0); }
  };

  return (
    <div className="feed">
      {!c && (
        <div className="empty" style={{ margin: 'auto', border: 0 }}>
          <span className="ms" style={{ fontSize: 48, color: 'var(--ok)' }}>task_alt</span>
          <h2>Alles erledigt</h2>
          <span>{queue === null ? 'Lade …' : 'Keine Clips warten aufs Review.'}</span>
          <button className="btn tonal" onClick={() => go('')}>Zur Live-Ansicht</button>
        </div>
      )}
      {c && (
        <div className="feed-card" onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
          style={{ transform: `translate(${dx}px, ${dy}px) rotate(${dx / 30}deg)` }}>
          <video key={c.id + c.version} src={clipVideo(c)} autoPlay loop playsInline muted={muted} onClick={() => setMuted((m) => !m)} />
          {dx > 60 && <div className="feed-stamp yes">POSTEN</div>}
          {dx < -60 && <div className="feed-stamp no">NEIN</div>}
          <div className="feed-top">
            <button className="icon-btn" onClick={() => go('review')} aria-label="Zurück"><span className="ms">arrow_back</span></button>
            <span className="tag">{queue!.length} offen</span>
            <span className="grow" />
            <button className="icon-btn" onClick={() => setMuted((m) => !m)} aria-label={muted ? 'Ton an' : 'Ton aus'}>
              <span className="ms">{muted ? 'volume_off' : 'volume_up'}</span>
            </button>
            <button className="icon-btn" onClick={() => go(`edit/${c.id}`)} aria-label="Bearbeiten"><span className="ms">content_cut</span></button>
          </div>
          <div className="feed-bottom" onPointerDown={(e) => e.stopPropagation()}>
            <div className="row small">
              <span className="tag">{SOURCE_LABEL[c.source].label}</span><span className="tag">Score {c.score}</span><span className="tag">{fmtDur(dur(c))}</span>
              {(c.qa.warnings?.length ?? 0) > 0 && <span className="tag" style={{ color: 'var(--warn)' }}>⚠ {c.qa.warnings![0]}</span>}
            </div>
            <h2>{c.title || 'Ohne Titel'}</h2>
            {asking ? (
              <div className="row">
                {REJECT_REASONS.map((r) => <button key={r} className="chip" onClick={() => reject(r)}>{r}</button>)}
                <button className="chip" onClick={() => reject('')}>Ohne Grund</button>
                <button className="btn text" onClick={() => setAsking(false)}>Abbrechen</button>
              </div>
            ) : (
              <div className="feed-actions">
                <button className="btn danger" onClick={() => setAsking(true)}><span className="ms">close</span>Nein</button>
                <button className="btn tonal" onClick={skip} aria-label="Später"><span className="ms">schedule</span></button>
                <button className="btn" onClick={approve}><span className="ms">check</span>Posten</button>
              </div>
            )}
            <div className="feed-hint">Wischen: rechts posten · links ablehnen · hoch später</div>
          </div>
        </div>
      )}
    </div>
  );
}
