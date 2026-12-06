// Live-Verbindung zum Director (WebSocket) plus Snackbar und Hash-Router.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { api, type Clip, type EventItem, type LevelState, type StatusData, type Word } from './api';

interface Live {
  status: StatusData | null;
  connected: boolean;
  events: EventItem[];
  words: Word[];
  clipVersion: number; // zählt hoch, wenn sich ein Clip ändert
  lastClip: Clip | null;
  momentsVersion: number; // zählt hoch, wenn Claude neue Momente gefunden hat
}

const LiveCtx = createContext<Live>({ status: null, connected: false, events: [], words: [], clipVersion: 0, lastClip: null, momentsVersion: 0 });
export const useLive = () => useContext(LiveCtx);

// Pegel kommen 10× pro Sekunde – eigener Kontext, damit nicht die ganze Seite mitrendert
const LevelsCtx = createContext<Record<string, LevelState>>({});
export const useLevels = () => useContext(LevelsCtx);

export function LiveProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<Live>({ status: null, connected: false, events: [], words: [], clipVersion: 0, lastClip: null, momentsVersion: 0 });
  const [levels, setLevels] = useState<Record<string, LevelState>>({});
  const retry = useRef(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    api.events().then((ev) => setState((s) => ({ ...s, events: ev }))).catch(() => undefined);

    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onopen = () => { retry.current = 0; setState((s) => ({ ...s, connected: true })); };
      ws.onclose = () => {
        setState((s) => ({ ...s, connected: false }));
        if (!closed) setTimeout(connect, Math.min(10000, 1000 * 2 ** retry.current++));
      };
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.type === 'levels') { setLevels(msg.levels); return; }
        setState((s) => {
          switch (msg.type) {
            case 'status': return { ...s, status: msg.status };
            case 'event': return { ...s, events: [msg, ...s.events].slice(0, 100) };
            case 'words': return { ...s, words: [...s.words, ...msg.words].slice(-80) };
            case 'clip': return { ...s, clipVersion: s.clipVersion + 1, lastClip: msg.clip };
            case 'moments': return { ...s, momentsVersion: s.momentsVersion + 1 };
            default: return s;
          }
        });
      };
    };
    connect();
    return () => { closed = true; ws?.close(); };
  }, []);

  return (
    <LiveCtx.Provider value={state}>
      <LevelsCtx.Provider value={levels}>{children}</LevelsCtx.Provider>
    </LiveCtx.Provider>
  );
}

// ---------------- Snackbar ----------------
interface Snack { id: number; text: string; error?: boolean }
const SnackCtx = createContext<(text: string, error?: boolean) => void>(() => undefined);
export const useSnack = () => useContext(SnackCtx);

export function SnackProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Snack[]>([]);
  const push = useCallback((text: string, error = false) => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, text, error }]);
    setTimeout(() => setItems((s) => s.filter((x) => x.id !== id)), error ? 6000 : 3500);
  }, []);
  return (
    <SnackCtx.Provider value={push}>
      {children}
      <div className="snackbar" role="status" aria-live="polite">
        {items.map((s) => (
          <div key={s.id} className={`snack${s.error ? ' error' : ''}`}>
            <span className="ms" aria-hidden>{s.error ? 'error' : 'check_circle'}</span>{s.text}
          </div>
        ))}
      </div>
    </SnackCtx.Provider>
  );
}

// ---------------- Router ----------------
export function useRoute(): [string, string[]] {
  const [hash, setHash] = useState(location.hash || '#/');
  useEffect(() => {
    const on = () => setHash(location.hash || '#/');
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  return [parts[0] ?? '', parts.slice(1)];
}

export const go = (path: string) => { location.hash = `#/${path}`; };

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): [T | null, boolean, () => void] {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [n, setN] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn().then((d) => alive && setData(d)).catch(() => undefined).finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, n]);
  return [data, loading, () => setN((x) => x + 1)];
}
