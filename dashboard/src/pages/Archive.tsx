import { useState } from 'react';
import { api, fmtClock, type StreamRow } from '../api';
import { TopBar } from '../App';
import { useAsync, useSnack } from '../store';
import { ClipCard, ClipDialog } from './Review';
import type { Clip } from '../api';

export function ArchivePage() {
  const snack = useSnack();
  const [streams, , reload] = useAsync(() => api.streams(), []);
  const [sel, setSel] = useState<string | null>(null);
  const [clips] = useAsync(() => (sel ? api.clips({ stream: sel }) : Promise.resolve([] as Clip[])), [sel]);
  const [open, setOpen] = useState<Clip | null>(null);
  const [busy, setBusy] = useState('');

  const act = async (id: string, fn: () => Promise<unknown>, msg: string) => {
    setBusy(id);
    try { await fn(); snack(msg); reload(); } catch (e) { snack((e as Error).message, true); } finally { setBusy(''); }
  };

  const state = (s: StreamRow) =>
    s.archived ? <span className="chip ok">Archiviert</span>
      : !s.ended ? <span className="chip wait"><span className="dot" style={{ color: 'var(--live)' }} />Live</span>
        : s.open ? <span className="chip wait">{s.open} offen</span> : <span className="chip selected">Bereit fürs NAS</span>;

  return (
    <>
      <TopBar title="Archiv" />
      <div className="page">
        <p className="muted" style={{ margin: 0 }}>Nach jedem Streamtag wandern Rohmaterial, Clips und Transkript aufs NAS, sobald alle Clips entschieden sind. Lokal bleibt nur „Bereit zum Posten“.</p>
        <div className="table-wrap">
          <table className="tbl">
            <thead><tr><th>Stream</th><th>Kategorie</th><th>Start</th><th>Clips</th><th>Frei</th><th>Status</th><th /></tr></thead>
            <tbody>
              {streams?.map((s) => (
                <tr key={s.id} className={sel === s.id ? 'sel' : ''} onClick={() => setSel(s.id)} style={{ cursor: 'pointer' }}>
                  <td className="mono">{s.id}</td>
                  <td>{s.game || '–'}</td>
                  <td className="mono">{fmtClock(s.started)}</td>
                  <td>{s.clips}</td>
                  <td>{s.approved}</td>
                  <td>{state(s)}</td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row" style={{ flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                      {!s.ended && <button className="btn text" disabled={!!busy} onClick={() => act(s.id, () => api.endStream(s.id), 'Stream beendet, Endabgleich läuft')}>Beenden</button>}
                      {!!s.ended && !s.archived && <button className="icon-btn" title="Endabgleich erneut" disabled={!!busy}
                        onClick={() => act(s.id, () => api.finalPass(s.id), 'Endabgleich gestartet')}><span className="ms">refresh</span></button>}
                      {!!s.ended && !s.archived && (
                        <button className="btn tonal" disabled={!!busy}
                          onClick={() => {
                            const force = s.open > 0 && confirm(`${s.open} Clip(s) sind noch offen. Trotzdem archivieren? Offene Clips werden nicht mehr angezeigt.`);
                            if (s.open > 0 && !force) return;
                            act(s.id, () => api.archive(s.id, force), 'Aufs NAS archiviert');
                          }}>
                          <span className="ms">cloud_upload</span>{busy === s.id ? 'Läuft …' : 'Archivieren'}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {streams?.length === 0 && <div className="empty">Noch keine Streams aufgezeichnet.</div>}
        {sel && <div className="clips">{clips?.map((c) => <ClipCard key={c.id} c={c} onOpen={() => setOpen(c)} />)}</div>}
      </div>
      {open && <ClipDialog clip={open} onClose={() => setOpen(null)} />}
    </>
  );
}
