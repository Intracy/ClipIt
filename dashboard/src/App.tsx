import { useEffect, useState, type ReactNode } from 'react';
import { api, AuthError } from './api';
import { LiveProvider, SnackProvider, go, useLive, useRoute } from './store';
import { LivePage } from './pages/Live';
import { ReviewPage } from './pages/Review';
import { FeedPage } from './pages/Feed';
import { EditorPage } from './pages/Editor';
import { ArchivePage } from './pages/Archive';
import { HighlightsPage } from './pages/Highlights';
import { SettingsPage } from './pages/Settings';

const NAV = [
  { path: '', label: 'Live', icon: 'sensors' },
  { path: 'review', label: 'Review', icon: 'video_library' },
  { path: 'highlights', label: 'Highlights', icon: 'auto_awesome' },
  { path: 'feed', label: 'Feed', icon: 'swipe_vertical' },
  { path: 'archiv', label: 'Archiv', icon: 'inventory_2' },
  { path: 'einstellungen', label: 'Setup', icon: 'tune' },
];

export function App() {
  const [auth, setAuth] = useState<'checking' | 'ok' | 'pin'>('checking');
  useEffect(() => {
    api.session().then(() => setAuth('ok')).catch((e) => setAuth(e instanceof AuthError ? 'pin' : 'ok'));
  }, []);
  if (auth === 'checking') return null;
  if (auth === 'pin') return <PinScreen onOk={() => setAuth('ok')} />;
  return (
    <SnackProvider>
      <LiveProvider>
        <Shell />
      </LiveProvider>
    </SnackProvider>
  );
}

function Shell() {
  const [page, args] = useRoute();
  const { status, connected } = useLive();
  const open = status?.review_open ?? 0;
  const feed = page === 'feed';

  let content: ReactNode;
  switch (page) {
    case 'review': content = <ReviewPage />; break;
    case 'feed': content = <FeedPage />; break;
    case 'edit': content = <EditorPage id={args[0]} />; break;
    case 'highlights': content = <HighlightsPage />; break;
    case 'archiv': content = <ArchivePage />; break;
    case 'einstellungen': content = <SettingsPage />; break;
    default: content = <LivePage />;
  }

  const item = (n: (typeof NAV)[number]) => (
    <a key={n.path} href={`#/${n.path}`} className={`rail-item${page === n.path || (page === 'edit' && n.path === 'review') ? ' active' : ''}`}>
      <span className="pill" style={{ position: 'relative' }}>
        <span className="ms" aria-hidden>{n.icon}</span>
        {n.path === 'review' && open > 0 && <span className="badge nav-badge">{open}</span>}
      </span>
      {n.label}
    </a>
  );

  return (
    <div className={`shell${feed ? ' shell-feed' : ''}`}>
      <nav className="rail" aria-label="Hauptnavigation">
        <button className="fab-rail" onClick={() => go('')} aria-label="ClipIt" style={{ border: 0, cursor: 'pointer' }}>
          <span className="ms">movie</span>
        </button>
        {NAV.map(item)}
        <div style={{ flex: 1 }} />
        <span className={`conn ${connected ? 'on' : ''}`} title={connected ? 'Mit Director verbunden' : 'Keine Verbindung'}>
          <span className="dot" />
        </span>
      </nav>
      <main className="main">{content}</main>
      {!feed && <nav className="navbar" aria-label="Navigation">{NAV.map(item)}</nav>}
    </div>
  );
}

function PinScreen({ onOk }: { onOk: () => void }) {
  const [pin, setPin] = useState('');
  const [err, setErr] = useState('');
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try { await api.login(pin); onOk(); } catch { setErr('PIN stimmt nicht'); setPin(''); }
  };
  return (
    <div className="pin-screen">
      <form className="card glow pin-card" onSubmit={submit}>
        <span className="label">ClipIt</span>
        <h1>Dashboard entsperren</h1>
        <label className="field">
          <span>PIN</span>
          <input type="password" inputMode="numeric" autoComplete="current-password" autoFocus value={pin}
            onChange={(e) => setPin(e.target.value)} aria-invalid={!!err} />
          {err && <span className="hint" style={{ color: 'var(--error)' }}>{err}</span>}
        </label>
        <button className="btn" type="submit" disabled={!pin}><span className="ms">lock_open</span>Entsperren</button>
      </form>
    </div>
  );
}

export function TopBar({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="topbar">
      <h1>{title}</h1>
      {children}
    </header>
  );
}
