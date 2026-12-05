import { useState } from 'react';
import { api, fmtClock, type RecordingsInfo, type StreamRow } from '../api';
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
  const [del, setDel] = useState<{ s: StreamRow; info: RecordingsInfo } | null>(null);

  const askDelete = async (s: StreamRow) => {
    setBusy(s.id);
    try { setDel({ s, info: await api.recordings(s.id) }); } catch (e) { snack((e as Error).message, true); } finally { setBusy(''); }
  };

  const act = async (id: string, fn: () => Promise<unknown>, msg: string) => {
    setBusy(id);
    try { await fn(); snack(msg); reload(); } catch (e) { snack((e as Error).message, true); } finally { setBusy(''); }
  };

  const state = (s: StreamRow) =>
    s.recordings_deleted ? <span className="chip" title="Rohmaterial gelöscht – Clips und Transkript sind noch da">Aufnahmen gelöscht</span>
      : s.archived ? <span className="chip ok">Archiviert</span>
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
                      {!!s.ended && !s.recordings_deleted && (
                        <button className="icon-btn" title="Aufnahmen (Rohmaterial) löschen" aria-label={`Aufnahmen von ${s.id} löschen`}
                          disabled={!!busy} onClick={() => askDelete(s)}><span className="ms">delete</span></button>
                      )}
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
      {del && <DeleteDialog s={del.s} info={del.info} onClose={() => setDel(null)}
        onConfirm={() => { const id = del.s.id; setDel(null); act(id, () => api.deleteRecordings(id), 'Aufnahmen gelöscht'); }} />}
    </>
  );
}

const gb = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(0, Math.round(b / 1e6))} MB`);

function DeleteDialog({ s, info, onClose, onConfirm }: { s: StreamRow; info: RecordingsInfo; onClose: () => void; onConfirm: () => void }) {
  const total = info.local_bytes + info.nas_bytes;
  const blocked = info.live || (info.archived && !info.nas_mounted);
  return (
    <div className="scrim" onClick={onClose}>
      <div className="dialog" role="alertdialog" aria-label="Aufnahmen löschen" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 480 }}>
        <h2>Aufnahmen von {s.id} löschen?</h2>
        <p>Löscht das Rohmaterial aller ISO-Spuren dieses Streams endgültig – es lässt sich nicht wiederherstellen.</p>
        <ul className="small" style={{ margin: 0 }}>
          {info.local_files > 0 && <li>Auf diesem Mac: {info.local_files} Segmente, {gb(info.local_bytes)}</li>}
          {info.nas_files > 0 && <li>Im NAS-Archiv: {info.nas_files} Datei(en), {gb(info.nas_bytes)}</li>}
          {total === 0 && info.nas_mounted && <li>Keine Aufnahmen mehr vorhanden – markiert den Stream nur als gelöscht.</li>}
        </ul>
        <p className="small muted">Bleiben erhalten: fertige Clips, „Bereit zum Posten“, Transkript und Rezepte. Clips lassen sich danach nicht mehr neu rendern oder umschneiden.</p>
        {info.live && <div className="test-result bad"><span className="ms">error</span>Stream läuft noch.</div>}
        {info.archived && !info.nas_mounted && <div className="test-result bad"><span className="ms">error</span>NAS-Archiv ist nicht eingehängt – dort liegen die Aufnahmen.</div>}
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button className="btn text" onClick={onClose}>Abbrechen</button>
          <button className="btn danger" disabled={blocked} onClick={onConfirm}><span className="ms">delete_forever</span>{total ? `${gb(total)} löschen` : 'Als gelöscht markieren'}</button>
        </div>
      </div>
    </div>
  );
}
