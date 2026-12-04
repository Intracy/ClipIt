// Status-Knöpfe für alle Verbindungen: grün = ok, gelb = Hinweis, rot = Fehler, grau = nicht eingerichtet/nicht nötig.
// Klick führt zur passenden Einstellung.
import { useState } from 'react';
import type { Connection } from '../api';
import { go, useLive } from '../store';

const STATE_LABEL: Record<Connection['state'], string> = { ok: 'OK', warn: 'Hinweis', error: 'Fehler', off: 'Aus' };

export function openSetting(section: string) {
  const scroll = () => {
    const el = document.getElementById(`settings-${section}`);
    if (!el) return false;
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 1600);
    return true;
  };
  if (location.hash.startsWith('#/einstellungen') && scroll()) return;
  go('einstellungen');
  let n = 0;
  const t = setInterval(() => { if (scroll() || ++n > 30) clearInterval(t); }, 100);
}

export function ConnectionBar({ compact = false, items }: { compact?: boolean; items?: Connection[] }) {
  const { status } = useLive();
  const [busy, setBusy] = useState(false);
  const [local, setLocal] = useState<Connection[] | null>(null);
  const list = local && (!status?.connections || local[0]?.checked >= (status.connections[0]?.checked ?? 0))
    ? local : items ?? status?.connections ?? [];
  if (!list.length) return null;

  const bad = list.filter((c) => c.state === 'error').length;
  const warn = list.filter((c) => c.state === 'warn').length;
  const refresh = async () => {
    setBusy(true);
    try { setLocal(await fetch('/api/connections/refresh', { method: 'POST' }).then((r) => r.json())); } finally { setBusy(false); }
  };

  return (
    <section className={`conn-bar${compact ? ' compact' : ''}`} aria-label="Verbindungen">
      <span className={`conn-summary ${bad ? 'error' : warn ? 'warn' : 'ok'}`}>
        <span className="ms" aria-hidden>{bad ? 'error' : warn ? 'warning' : 'check_circle'}</span>
        {bad ? `${bad} Verbindung${bad > 1 ? 'en' : ''} gestört` : warn ? `${warn} Hinweis${warn > 1 ? 'e' : ''}` : 'Alles verbunden'}
      </span>
      <div className="conn-list">
        {list.map((c) => (
          <button key={c.key} className={`conn-btn ${c.state}`} onClick={() => openSetting(c.section)}
            title={`${c.label}: ${c.text}`} aria-label={`${c.label}: ${STATE_LABEL[c.state]} – ${c.text}`}>
            <span className="ms" aria-hidden>{c.icon}</span>
            <span className="conn-name">{c.label}</span>
            <span className="conn-dot" aria-hidden />
            {!compact && <span className="conn-text">{c.text}</span>}
          </button>
        ))}
      </div>
      <button className="icon-btn" onClick={refresh} disabled={busy} aria-label="Alle Verbindungen jetzt prüfen" title="Jetzt prüfen">
        <span className={`ms${busy ? ' spin' : ''}`}>refresh</span>
      </button>
    </section>
  );
}
