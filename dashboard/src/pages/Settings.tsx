// Einstellungen im Browser bearbeiten. Speichern schreibt clipit.toml, .env und mediamtx.yml auf dem Mac Mini
// und startet ClipIt neu. Zugangsdaten werden nie angezeigt, nur „gesetzt“.
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { TopBar } from '../App';
import { useSnack } from '../store';
import { ConnectionBar } from '../components/ConnectionBar';

type Cfg = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
interface SecretState { label: string; set: boolean; hint: string }
interface SettingsData {
  config: Cfg;
  secrets: Record<string, SecretState>;
  mediamtx: { password_set: boolean; path: string };
  default_prices?: Record<string, number[]>;
  fonts?: string[];
  files: { config: string; env: string };
}

type Field =
  | { k: string; label: string; type: 'text' | 'number' | 'bool' | 'list' | 'url'; help?: string; step?: number; min?: number; max?: number }
  | { k: string; label: string; type: 'select'; options: [string, string][] | 'fonts'; help?: string }
  | { k: string; label: string; type: 'secret'; help?: string };

interface Section { id: string; title: string; icon: string; intro?: string; test?: string; fields: Field[]; extra?: 'stream-deck' | 'obs' | 'prices' | 'emotes' | 'discover' | 'twitch' }

const CLAUDE_MODELS: [string, string][] = [
  ['claude-haiku-5-5', 'Haiku 5.5 – schnell, günstig'],
  ['claude-sonnet-5-5', 'Sonnet 5.5 – stärker'],
  ['claude-opus-5-5', 'Opus 5.5 – am stärksten, teuer'],
];
const WHISPER: [string, string][] = [
  ['mlx-community/whisper-base-mlx', 'base – sehr schnell, ungenau'],
  ['mlx-community/whisper-small-mlx', 'small – schnell (Standard live)'],
  ['mlx-community/whisper-medium-mlx', 'medium – genauer, langsamer'],
  ['mlx-community/whisper-large-v3-turbo', 'large-v3-turbo – beste Qualität'],
];

const SECTIONS: Section[] = [
  {
    id: 'zugang', title: 'Dashboard & Stream Deck', icon: 'lock', extra: 'stream-deck', fields: [
      { k: 'server.pin', label: 'PIN fürs Dashboard', type: 'text', help: 'Am Mac Mini selbst nicht nötig. Leer = ohne PIN (nicht empfohlen).' },
      { k: 'server.public_host', label: 'Adresse des Mac Mini im Netz', type: 'text', help: 'Feste IP, z. B. 192.168.1.50 – für Links in Push-Nachrichten und die OBS-Dateien.' },
      { k: 'server.trigger_key', label: 'Stream-Deck-Schlüssel', type: 'text', help: 'Langer Zufallswert, steht in der Stream-Deck-Adresse.' },
    ],
  },
  {
    id: 'obs', title: 'Streaming-PC', icon: 'desktop_windows', test: 'obs', extra: 'discover',
    intro: 'Der Rechner mit OBS (Windows oder Mac). Über diese Adresse steuert ClipIt OBS (Sync-Blitz, Szenen) und prüft die Verbindung.',
    fields: [
      { k: 'obs.host', label: 'IP des Streaming-PC', type: 'text', help: 'z. B. 192.168.1.20 – am besten im Router fest vergeben. Unter Windows: ipconfig → IPv4-Adresse.' },
      { k: 'obs.port', label: 'obs-websocket-Port', type: 'number', min: 1, max: 65535, help: 'OBS → Werkzeuge → WebSocket-Server-Einstellungen (Standard 4455).' },
      { k: '$OBS_WEBSOCKET_PASSWORD', label: 'WebSocket-Passwort', type: 'secret' },
      { k: 'obs.restrict_sender', label: 'Nur dieser PC darf Spuren an den Mac Mini senden', type: 'bool', help: 'Sicherer; sonst darf jedes Gerät im Heimnetz mit dem Empfangs-Passwort senden. Ändert mediamtx.yml.' },
      { k: 'obs.sync_media_source', label: 'Name der Sync-Quelle in OBS', type: 'text' },
      { k: 'stream.stop_with_obs', label: 'Stoppt der Stream in OBS, sofort Aufnahme und ISO-Eingänge beenden', type: 'bool', help: 'Danach startet gleich der Endabgleich. Aus = ClipIt wartet, bis 90 s lang keine Spuren mehr kommen.' },
    ],
  },
  {
    id: 'empfang', title: 'Empfang aus OBS', icon: 'settings_input_antenna', test: 'mediamtx', extra: 'obs',
    intro: 'Passwort, mit dem OBS die Einzelspuren an den Mac Mini schickt. Ändern startet den Empfang neu – danach die OBS-Dateien neu laden.',
    fields: [],
  },
  {
    id: 'claude', title: 'Claude', icon: 'auto_awesome', test: 'claude', extra: 'prices', fields: [
      { k: '$ANTHROPIC_API_KEY', label: 'API-Key', type: 'secret', help: 'Aus der Claude Console. Mit Max/Ultra die Console-Organisation verknüpfen, dann zahlt das monatliche API-Guthaben.' },
      { k: 'claude.model_live', label: 'Modell live', type: 'select', options: CLAUDE_MODELS },
      { k: 'claude.model_final', label: 'Modell Endabgleich', type: 'select', options: CLAUDE_MODELS },
      { k: 'claude.interval_minutes', label: 'Highlight-Suche alle … Minuten', type: 'number', step: 0.5, min: 1 },
      { k: 'claude.window_minutes', label: 'Fensterlänge (Minuten)', type: 'number', step: 0.5, min: 2 },
      { k: 'claude.budget_per_stream', label: 'Automatische Clips pro Stream', type: 'number', min: 0, help: 'Stream Deck, Sprachbefehl und Zuschauer-Clips zählen nicht mit.' },
      { k: 'claude.min_score', label: 'Mindest-Score (0–100)', type: 'number', min: 0, max: 100 },
      { k: 'claude.daily_cost_limit_usd', label: 'Tageslimit (US-$)', type: 'number', step: 0.5, min: 0 },
      { k: 'claude.effort', label: 'Denktiefe', type: 'select', options: [['low', 'gering – schnell, günstig'], ['medium', 'mittel (empfohlen)'], ['high', 'hoch – gründlicher, teurer']], help: 'Wie gründlich Claude vor der Auswahl nachdenkt.' },
      { k: 'claude.vision_qa', label: 'Sichtprüfung der fertigen Clips (3 Standbilder)', type: 'bool' },
    ],
  },
  {
    id: 'twitch', title: 'Twitch', icon: 'live_tv', test: 'twitch', extra: 'twitch', fields: [
      { k: 'twitch.broadcaster_login', label: 'Kanalname', type: 'text' },
      { k: '$TWITCH_CLIENT_ID', label: 'Client-ID', type: 'secret' },
      { k: '$TWITCH_CLIENT_SECRET', label: 'Client-Secret', type: 'secret' },
      { k: '$TWITCH_REFRESH_TOKEN', label: 'Refresh-Token', type: 'secret', help: 'Am einfachsten unten mit „Mit Twitch verbinden“ – dann wird er automatisch eingetragen.' },
      { k: 'twitch.latency_s', label: 'Stream-Verzögerung (s)', type: 'number', step: 0.5, min: 0, help: 'Für Zuschauer-Clips ohne genaue Position.' },
      { k: 'twitch.clips_after_end_h', label: 'Zuschauer-Clips nach Streamende holen (h)', type: 'number', min: 0 },
    ],
  },
  {
    id: 'chat', title: 'Chat-Reaktionen', icon: 'forum', extra: 'emotes', fields: [
      { k: 'chat.enabled', label: 'Chat auswerten', type: 'bool' },
      { k: 'chat.trigger', label: 'Chat-Ausbrüche lösen Clips aus', type: 'bool', help: 'Aus = nur Signal für Claude.' },
      { k: 'chat.spike_factor', label: 'Ausbruch ab … × üblicher Rate', type: 'number', step: 0.5, min: 1.5 },
      { k: 'chat.min_messages', label: 'Mindestens Nachrichten pro 5 s', type: 'number', min: 1 },
      { k: 'chat.min_reactions', label: 'Reaktionswelle ab … Emotes', type: 'number', min: 1 },
      { k: 'chat.delay_s', label: 'Chat-Verzögerung (s)', type: 'number', min: 0 },
      { k: 'chat.cooldown_s', label: 'Mindestabstand zwischen Chat-Clips (s)', type: 'number', min: 10 },
    ],
  },
  {
    id: 'transkript', title: 'Transkription', icon: 'subtitles', fields: [
      { k: 'transcribe.live_model', label: 'Modell live', type: 'select', options: WHISPER, help: 'Bleibt die Transkript-Verzögerung im Live-Bild unter ~20 s, darf es ein größeres Modell sein.' },
      { k: 'transcribe.final_model', label: 'Modell nach dem Stream', type: 'select', options: WHISPER },
      { k: 'transcribe.voice_phrases', label: 'Sprachbefehle (eine Phrase pro Zeile)', type: 'list' },
    ],
  },
  {
    id: 'clips', title: 'Clips', icon: 'movie', fields: [
      { k: 'render.target_min_seconds', label: 'Ziellänge ab (s)', type: 'number', min: 5 },
      { k: 'render.target_max_seconds', label: 'Ziellänge bis (s)', type: 'number', min: 5 },
      { k: 'render.max_seconds', label: 'Höchstlänge (s)', type: 'number', min: 10, max: 180 },
      { k: 'moment.before_s', label: 'Bei Auslöser: so weit zurückschauen (s)', type: 'number', min: 10 },
      { k: 'moment.after_s', label: 'Bei Auslöser: so weit nachschauen (s)', type: 'number', min: 5 },
      { k: 'render.caption_size', label: 'Untertitel-Größe (px bei 1080 Breite)', type: 'number', min: 30, max: 140 },
      { k: 'render.font', label: 'Untertitel-Schrift', type: 'select', options: 'fonts', help: 'Vorgabe für neue Clips. Im Editor je Clip änderbar.' },
      { k: 'render.caption_max_chars', label: 'Untertitel: max. Zeichen pro Einblendung', type: 'number', min: 6, max: 40, help: 'Weniger = kürzere, schnellere Einblendungen (höchstens 3 Wörter). Ein einzelnes langes Wort steht trotzdem allein da.' },
      { k: 'render.game_volume', label: 'Spiel-Lautstärke im Clip (0–1)', type: 'number', step: 0.05, min: 0, max: 1 },
      { k: 'render.video_bitrate', label: 'Video-Bitrate', type: 'text', help: 'z. B. 16M' },
    ],
  },
  {
    id: 'push', title: 'Push aufs Handy', icon: 'notifications', test: 'ntfy', fields: [
      { k: 'notify.ntfy_url', label: 'ntfy-Adresse', type: 'url', help: 'z. B. https://ntfy.sh/<geheimer-name> – in der ntfy-App abonnieren.' },
      { k: 'notify.batch_minutes', label: 'Bündeln (Minuten)', type: 'number', min: 0 },
    ],
  },
  {
    id: 'ordner', title: 'Archiv & Ordner', icon: 'folder', test: 'archive', fields: [
      { k: 'paths.archive', label: 'NAS-Archiv', type: 'text', help: 'Eingehängte Synology-Freigabe, z. B. /Volumes/ClipIt-Archiv' },
      { k: 'archive.combine', label: 'Pro Spur eine durchgehende Videodatei archivieren', type: 'bool', help: 'Aus den 10-s-Segmenten zusammengefügt. Bei einer Unterbrechung entsteht ab dort eine zweite Datei. Aus = Einzelsegmente (unverändert).' },
      { k: 'archive.compress', label: 'ISO-Videos vor dem Archivieren komprimieren (Web-Qualität)', type: 'bool', help: 'HEVC per Hardware-Encoder, Ton unverändert. Spart etwa 75 % Platz gegenüber den Live-ISOs. Gilt für „eine Datei pro Spur“.' },
      { k: 'archive.video_bitrate', label: 'Video-Bitrate im Archiv', type: 'text', help: '5M = guter Kompromiss für 1080p30 (ca. 2,2 GB pro Stunde und Spur). 3M kleiner, 8M fast verlustfrei.' },
      { k: 'archive.max_height', label: 'Maximale Höhe im Archiv (px)', type: 'number', step: 1, min: 360, max: 2160 },
      { k: 'archive.fps', label: 'Bildrate im Archiv', type: 'number', step: 1, min: 15, max: 60 },
      { k: 'paths.ready', label: 'Ordner „Bereit zum Posten“', type: 'text' },
      { k: 'paths.recordings', label: 'Aufnahmen (muss zu mediamtx.yml passen)', type: 'text' },
    ],
  },
  {
    id: 'resolve', title: 'DaVinci Resolve', icon: 'video_settings', fields: [
      { k: 'resolve.mode', label: 'Modus', type: 'select', options: [['direct', 'Skript (Standard)'], ['agent', 'Claude-Agent über MCP']] },
      { k: 'resolve.project_prefix', label: 'Projektname', type: 'text' },
      { k: 'resolve.mcp_command', label: 'MCP-Startbefehl (nur Agent-Modus)', type: 'text' },
    ],
  },
];

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const getPath = (o: Cfg, path: string): any => path.split('.').reduce((a, k) => (a == null ? a : a[k]), o);
function setPath(o: Cfg, path: string, value: unknown): Cfg {
  const [head, ...rest] = path.split('.');
  return { ...o, [head]: rest.length ? setPath(o[head] ?? {}, rest.join('.'), value) : value };
}
const randomKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');

export function SettingsPage() {
  const snack = useSnack();
  const [data, setData] = useState<SettingsData | null>(null);
  const [draft, setDraft] = useState<Cfg | null>(null);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [mtxPw, setMtxPw] = useState('');
  const [tests, setTests] = useState<Record<string, { ok: boolean; text: string } | 'busy'>>({});
  const [restarting, setRestarting] = useState(false);
  const [error, setError] = useState('');
  const [found, setFound] = useState<null | 'busy' | { mac: string; found: { ip: string; name: string }[]; error?: string }>(null);

  const load = () => fetch('/api/settings').then((r) => r.json()).then((d: SettingsData) => {
    setData(d); setDraft(d.config); setSecrets({}); setMtxPw('');
  }).catch((e) => setError(String(e)));
  useEffect(() => { load(); }, []);

  const dirty = useMemo(() => !!data && !!draft && (JSON.stringify(data.config) !== JSON.stringify(draft)
    || Object.values(secrets).some((v) => v.trim()) || !!mtxPw), [data, draft, secrets, mtxPw]);

  const save = async () => {
    setError('');
    const body = {
      config: JSON.stringify(data?.config) !== JSON.stringify(draft) ? draft : null,
      secrets: Object.fromEntries(Object.entries(secrets).filter(([, v]) => v.trim())),
      mediamtx_password: mtxPw || null,
    };
    const r = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const res = await r.json();
    if (!r.ok) { setError(typeof res.detail === 'string' ? res.detail : JSON.stringify(res.detail)); return; }
    snack(res.notes.join(' · '));
    if (res.restart) {
      setRestarting(true);
      await new Promise((ok) => setTimeout(ok, 2500));
      for (let i = 0; i < 40; i++) {
        try { if ((await fetch('/api/health')).ok) break; } catch { /* startet noch */ }
        await new Promise((ok) => setTimeout(ok, 1000));
      }
      location.reload();
    }
  };

  const test = async (what: string) => {
    setTests((t) => ({ ...t, [what]: 'busy' }));
    const typed = Object.fromEntries(Object.entries(secrets).filter(([, v]) => v.trim()));
    const r = await fetch(`/api/settings/test/${what}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ secrets: typed }) }).then((x) => x.json()).catch((e) => ({ ok: false, text: String(e) }));
    setTests((t) => ({ ...t, [what]: r }));
  };

  if (!draft || !data) return <div className="page">{error ? <div className="empty">{error}</div> : <div className="spinner" />}</div>;
  const set = (k: string, v: unknown) => setDraft((d) => setPath(d!, k, v));

  const renderField = (f: Field): ReactNode => {
    if (f.type === 'secret') {
      const name = f.k.slice(1);
      const st = data.secrets[name];
      return (
        <label className="field" key={f.k}>
          <span>{f.label} {st?.set ? <span className="chip ok" style={{ height: 22 }}>gesetzt {st.hint}</span> : <span className="chip wait" style={{ height: 22 }}>fehlt</span>}</span>
          <input type="password" autoComplete="new-password" placeholder={st?.set ? 'unverändert – zum Ändern neu eingeben' : 'eintragen'}
            value={secrets[name] ?? ''} onChange={(e) => setSecrets({ ...secrets, [name]: e.target.value })} />
          {f.help && <span className="hint">{f.help}</span>}
        </label>
      );
    }
    const v = getPath(draft, f.k);
    if (f.type === 'bool') {
      return (
        <div className="list" key={f.k} style={{ gap: 4 }}>
          <label className="switch"><input type="checkbox" checked={!!v} onChange={(e) => set(f.k, e.target.checked)} />{f.label}</label>
          {f.help && <span className="hint">{f.help}</span>}
        </div>
      );
    }
    let input: ReactNode;
    if (f.type === 'select') {
      const base: [string, string][] = f.options === 'fonts' ? (data.fonts ?? []).map((n) => [n, n]) : f.options;
      const opts = base.some(([o]) => o === v) ? base : [...base, [String(v), String(v)] as [string, string]];
      input = <select value={v} onChange={(e) => set(f.k, e.target.value)}>{opts.map(([o, l]) => <option key={o} value={o}>{l}</option>)}</select>;
    } else if (f.type === 'list') {
      input = <textarea rows={3} value={(v ?? []).join('\n')} onChange={(e) => set(f.k, e.target.value.split('\n').map((x) => x.trim()).filter(Boolean))} />;
    } else if (f.type === 'number') {
      input = <input type="number" step={f.step ?? 1} min={f.min} max={f.max} value={v ?? ''} onChange={(e) => set(f.k, e.target.value === '' ? 0 : Number(e.target.value))} />;
    } else {
      input = <input type={f.type === 'url' ? 'url' : 'text'} value={v ?? ''} onChange={(e) => set(f.k, e.target.value)} />;
    }
    return <label className="field" key={f.k}><span>{f.label}</span>{input}{f.help && <span className="hint">{f.help}</span>}</label>;
  };

  const discover = async () => {
    setFound('busy');
    try {
      const r = await fetch(`/api/obs/discover?port=${draft.obs.port || 4455}`).then((x) => x.json());
      setFound(r);
    } catch (e) { setFound({ mac: '', found: [], error: String(e) }); }
  };

  const extra = (s: Section): ReactNode => {
    const origin = `http://${draft.server.public_host || location.hostname}:${draft.server.port}`;
    if (s.extra === 'discover') return (
      <div className="list">
        <button className="btn tonal" style={{ alignSelf: 'flex-start' }} onClick={discover} disabled={found === 'busy'}>
          <span className={`ms${found === 'busy' ? ' spin' : ''}`}>{found === 'busy' ? 'progress_activity' : 'radar'}</span>
          {found === 'busy' ? 'Suche im Netzwerk …' : 'Im Netzwerk suchen'}
        </button>
        {found && found !== 'busy' && (found.found.length ? (
          <div className="list">
            <span className="hint">Gefunden (OBS-WebSocket offen) – antippen zum Übernehmen:</span>
            {found.found.map((f) => (
              <button key={f.ip} className={`chip${draft.obs.host === f.ip ? ' selected' : ''}`} style={{ alignSelf: 'flex-start' }} onClick={() => set('obs.host', f.ip)}>
                <span className="ms" style={{ fontSize: 18 }}>desktop_windows</span>{f.ip}{f.name ? ` · ${f.name}` : ''}
              </button>
            ))}
          </div>
        ) : (
          <span className="hint">Kein Rechner mit offenem Port {draft.obs.port || 4455} im Netz {found.mac ? found.mac.replace(/\.\d+$/, '.x') : ''} gefunden.
            OBS offen und WebSocket-Server aktiviert? Windows-Firewall erlaubt OBS im privaten Netzwerk?</span>
        ))}
      </div>
    );
    if (s.extra === 'stream-deck') return (
      <div className="list">
        <button className="btn text" style={{ alignSelf: 'flex-start' }} onClick={() => set('server.trigger_key', randomKey())}><span className="ms">casino</span>Neuen Schlüssel erzeugen</button>
        <span className="hint">Stream Deck → System → Website (im Hintergrund):</span>
        <code className="mono small" style={{ wordBreak: 'break-all' }}>{origin}/api/trigger/deck?key={draft.server.trigger_key || '…'}</code>
      </div>
    );
    if (s.extra === 'twitch') return (
      <TwitchConnect ready={!!data.secrets.TWITCH_CLIENT_ID?.set} unsaved={JSON.stringify(data.config.twitch) !== JSON.stringify(draft.twitch)} />
    );
    if (s.extra === 'obs') return (
      <div className="list">
        <label className="field">
          <span>Empfangs-Passwort {data.mediamtx.password_set ? <span className="chip ok" style={{ height: 22 }}>gesetzt</span> : <span className="chip wait" style={{ height: 22 }}>fehlt</span>}</span>
          <input type="password" autoComplete="new-password" placeholder="unverändert" value={mtxPw} onChange={(e) => setMtxPw(e.target.value)} />
          <span className="hint">6–64 Zeichen, nur Buchstaben, Ziffern und . _ ~ - · gespeichert in {data.mediamtx.path}</span>
        </label>
        <button className="btn text" style={{ alignSelf: 'flex-start' }} onClick={() => setMtxPw(randomKey())}><span className="ms">casino</span>Zufälliges Passwort</button>
        <ObsExport ready={data.mediamtx.password_set} extras={(data.config.tracks?.extra ?? []).length} unsaved={JSON.stringify(data.config.tracks) !== JSON.stringify(draft.tracks)} />
      </div>
    );
    if (s.extra === 'prices') {
      const models = Array.from(new Set([draft.claude.model_live, draft.claude.model_final]));
      return (
        <div className="list">
          <span className="label">Preise in US-$ pro Million Tokens (für Kostenanzeige und Tageslimit)</span>
          {models.map((m: string) => {
            const p: number[] = draft.claude.prices?.[m] ?? data.default_prices?.[m] ?? [0, 0];
            const upd = (i: number, val: number) => { const n = [...p]; n[i] = val; set('claude.prices', { ...(draft.claude.prices ?? {}), [m]: n }); };
            return (
              <div key={m} className="row" style={{ flexWrap: 'nowrap' }}>
                <span className="mono small grow">{m}</span>
                <label className="field" style={{ width: 110 }}><span>Eingabe</span><input type="number" step={0.01} value={p[0]} onChange={(e) => upd(0, Number(e.target.value))} /></label>
                <label className="field" style={{ width: 110 }}><span>Ausgabe</span><input type="number" step={0.01} value={p[1]} onChange={(e) => upd(1, Number(e.target.value))} /></label>
              </div>
            );
          })}
          <span className="hint">Vorbelegt mit der Anthropic-Preisliste (Stand 11/2026). Nur ändern, wenn sich die Preise ändern: platform.claude.com → Pricing.</span>
        </div>
      );
    }
    if (s.extra === 'emotes') {
      const moods: [string, string][] = [['laugh', '😂 Lachen'], ['hype', '🔥 Wow/Hype'], ['tension', '😬 Spannung'], ['fail', '💀 Fail']];
      return (
        <div className="list">
          <span className="label">Emotes je Stimmung (eigene Kanal- und 7TV-Emotes ergänzen)</span>
          {moods.map(([m, l]) => (
            <label key={m} className="field"><span>{l}</span>
              <input value={(draft.chat.emotes?.[m] ?? []).join(' ')} onChange={(e) => set(`chat.emotes.${m}`, e.target.value.split(/\s+/).filter(Boolean))} />
            </label>
          ))}
          <span className="hint">Mit Leerzeichen trennen, Groß-/Kleinschreibung wie im Chat.</span>
        </div>
      );
    }
    return null;
  };

  return (
    <>
      <TopBar title="Setup">
        <a className="btn text hide-compact" href="#settings-iso"><span className="ms">video_camera_back</span>ISO-Spuren</a>
        <a className="btn text hide-compact" href="#settings-layouts"><span className="ms">crop</span>Layouts</a>
      </TopBar>
      <div className="page" style={{ paddingBottom: dirty ? 120 : undefined }}>
        <ConnectionBar />
        <p className="muted" style={{ margin: 0 }}>Änderungen werden auf dem Mac Mini gespeichert ({data.files.config}, Zugangsdaten in {data.files.env}).
          Speichern startet ClipIt kurz neu; eine laufende Aufnahme geht dabei nicht verloren.</p>
        <div className="settings-grid">
          {SECTIONS.map((s) => {
            const t = s.test ? tests[s.test] : undefined;
            return (
              <section key={s.id} className="card settings-card" id={`settings-${s.id}`}>
                <div className="row"><span className="ms" style={{ color: 'var(--primary)' }}>{s.icon}</span><h2 className="grow" style={{ fontSize: 18 }}>{s.title}</h2>
                  {s.test && <button className="btn text" disabled={t === 'busy'} onClick={() => test(s.test!)}><span className="ms">network_check</span>Testen</button>}
                </div>
                {s.intro && <p className="small muted" style={{ margin: 0 }}>{s.intro}</p>}
                {t && t !== 'busy' && (
                  <div className={`test-result ${t.ok ? 'ok' : 'bad'}`}><span className="ms">{t.ok ? 'check_circle' : 'error'}</span>{t.text}</div>
                )}
                {s.fields.map(renderField)}
                {extra(s)}
              </section>
            );
          })}
          <IsoCard draft={draft} set={set} />
          <LayoutsCard draft={draft} set={set} />
        </div>
      </div>
      {dirty && (
        <div className="save-bar" role="region" aria-label="Ungespeicherte Änderungen">
          <span className="grow">{error ? <span style={{ color: 'var(--error)' }}>{error}</span> : 'Ungespeicherte Änderungen'}</span>
          <button className="btn text" onClick={() => { setDraft(data.config); setSecrets({}); setMtxPw(''); setError(''); }}>Verwerfen</button>
          <button className="btn" onClick={save}><span className="ms">save</span>Speichern & neu starten</button>
        </div>
      )}
      {restarting && (
        <div className="scrim"><div className="dialog" style={{ textAlign: 'center' }}><div className="spinner" style={{ margin: '0 auto 16px' }} /><h2>ClipIt startet neu …</h2><p className="muted">Gleich geht's weiter.</p></div></div>
      )}
    </>
  );
}

function LayoutsCard({ draft, set }: { draft: Cfg; set: (k: string, v: unknown) => void }) {
  const layouts: Record<string, { match: string[]; facecam_crop: number[]; game_crop: number[] }> = draft.layouts ?? {};
  const [newName, setNewName] = useState('');
  const upd = (name: string, key: string, value: unknown) => set('layouts', { ...layouts, [name]: { ...layouts[name], [key]: value } });
  const crop = (name: string, key: 'facecam_crop' | 'game_crop', label: string) => (
    <div className="field"><span>{label} (x, y, Breite, Höhe als Anteil 0–1)</span>
      <div className="row" style={{ flexWrap: 'nowrap' }}>
        {[0, 1, 2, 3].map((i) => (
          <input key={i} type="number" step={0.01} min={0} max={1} style={{ minWidth: 0 }} value={layouts[name][key]?.[i] ?? 0}
            onChange={(e) => { const n = [...(layouts[name][key] ?? [0, 0, 1, 1])]; n[i] = Number(e.target.value); upd(name, key, n); }} />
        ))}
      </div>
    </div>
  );
  return (
    <section className="card settings-card" id="settings-layouts" style={{ gridColumn: '1 / -1' }}>
      <div className="row"><span className="ms" style={{ color: 'var(--primary)' }}>crop</span><h2 className="grow" style={{ fontSize: 18 }}>Layout-Presets</h2></div>
      <p className="small muted" style={{ margin: 0 }}>Welcher Teil von Facecam und Spiel im 9:16-Clip landet. „default“ gilt immer, andere Presets greifen automatisch, wenn die Twitch-Kategorie einen der Begriffe enthält.</p>
      <div className="settings-grid">
        {Object.keys(layouts).map((name) => (
          <div key={name} className="card" style={{ background: 'var(--surface-low)' }}>
            <div className="row"><span className="mono grow">{name}</span>
              {name !== 'default' && <button className="icon-btn" aria-label={`${name} entfernen`} onClick={() => { const n = { ...layouts }; delete n[name]; set('layouts', n); }}><span className="ms">delete</span></button>}
            </div>
            {name !== 'default' && (
              <label className="field"><span>Twitch-Kategorien (mit Komma trennen)</span>
                <input value={(layouts[name].match ?? []).join(', ')} onChange={(e) => upd(name, 'match', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))} />
              </label>
            )}
            {crop(name, 'facecam_crop', 'Facecam')}
            {crop(name, 'game_crop', 'Spiel')}
          </div>
        ))}
      </div>
      <div className="row">
        <input placeholder="Neues Preset, z. B. valorant" value={newName} onChange={(e) => setNewName(e.target.value.replace(/[^a-z0-9_-]/gi, '').toLowerCase())} style={{ maxWidth: 260 }} />
        <button className="btn tonal" disabled={!newName || !!layouts[newName]} onClick={() => { set('layouts', { ...layouts, [newName]: { match: [], facecam_crop: [0, 0, 1, 1], game_crop: [0, 0, 1, 1] } }); setNewName(''); }}>
          <span className="ms">add</span>Preset anlegen
        </button>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- ISO-Spuren
interface ExtraIso {
  id: string; name: string; audio_only: boolean; obs_source: string; audio_track: number;
  transcribe: boolean; speaker: string; mix: boolean; volume: number;
}
interface CoreIso { name: string; obs_source: string; transcribe: boolean; speaker: string; mix: boolean; volume: number; audio_only: boolean }
// Feste ISOs: Pfad und OBS-Audiospur bleiben fest (Layouts, Sync und OBS-Vorlagen bauen darauf), der Rest ist einstellbar
const CORE_ISOS: [string, string, number, string][] = [
  ['facecam', 'Kamera + Mikrofon', 2, 'video_camera_front'], ['game', 'Spiel mit Spielton', 3, 'stadia_controller'],
  ['guests', 'Discord-Ton', 4, 'groups'],
];
const CORE_FALLBACK: Record<string, CoreIso> = {
  facecam: { name: 'Facecam', obs_source: 'Kamera', transcribe: true, speaker: 'Tobias', mix: true, volume: 1, audio_only: false },
  game: { name: 'Game', obs_source: 'Spiel', transcribe: false, speaker: 'Game', mix: true, volume: 1, audio_only: false },
  guests: { name: 'Gäste (Discord)', obs_source: 'Discord', transcribe: true, speaker: 'Gäste', mix: true, volume: 1, audio_only: true },
};
const slug = (v: string) => v.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ß/g, 'ss')
  .replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 32);

function IsoCard({ draft, set }: { draft: Cfg; set: (k: string, v: unknown) => void }) {
  const extras: ExtraIso[] = draft.tracks?.extra ?? [];
  const [name, setName] = useState('');
  const [audioOnly, setAudioOnly] = useState(false);
  const id = slug(name);
  const taken = new Set([...CORE_ISOS.map((c) => c[0]), ...extras.map((e) => e.id)]);
  const used = new Set([2, 3, 4, ...extras.map((e) => e.audio_track).filter((t) => t > 1)]);
  const freeTrack = [5, 6].find((t) => !used.has(t));
  const upd = (i: number, patch: Partial<ExtraIso>) => set('tracks.extra', extras.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  const add = () => {
    set('tracks.extra', [...extras, { id, name: name.trim(), audio_only: audioOnly, obs_source: name.trim(), audio_track: 0,
      transcribe: audioOnly, speaker: name.trim(), mix: true, volume: 1 }]);
    setName(''); setAudioOnly(false);
  };
  return (
    <section className="card settings-card" id="settings-iso" style={{ gridColumn: '1 / -1' }}>
      <div className="row"><span className="ms" style={{ color: 'var(--primary)' }}>video_camera_back</span><h2 className="grow" style={{ fontSize: 18 }}>ISO-Spuren</h2></div>
      <p className="small muted" style={{ margin: 0 }}>Jede ISO-Spur kommt per Source Record aus OBS, wird als eigene Aufnahme gespeichert, im Live-Reiter angezeigt und archiviert.
        Neue Spuren: anlegen, speichern (richtet den Empfang ein), dann unter „Empfang aus OBS“ die Szenensammlung neu erzeugen und in OBS importieren.</p>
      <div className="iso-list">
        {CORE_ISOS.map(([cid, what, tr, icon]) => {
          const c: CoreIso = { ...CORE_FALLBACK[cid], ...(draft.tracks?.core?.[cid] ?? {}) };
          const up = (k: keyof CoreIso, v: unknown) => set(`tracks.core.${cid}`, { ...c, [k]: v });
          const game = cid === 'game';
          const vol: number = game ? (draft.render?.game_volume ?? 0.6) : c.volume;
          return (
            <div key={cid} className="iso-row card" style={{ background: 'var(--surface-low)' }}>
              <div className="row">
                <span className="ms" aria-hidden>{icon}</span>
                <span className="grow"><b>{c.name || CORE_FALLBACK[cid].name}</b> <span className="mono small muted">/{cid}</span> <span className="muted small">· {what}</span></span>
                {c.audio_only && <span className="chip selected" style={{ height: 24 }}>nur Ton</span>}
                <span className="chip" style={{ height: 24 }} title="Feste Spur – Pfad und Audiospur lassen sich nicht ändern">
                  <span className="ms" style={{ fontSize: 16 }}>lock</span>Spur {tr}</span>
              </div>
              <div className="iso-grid">
                <label className="field"><span>Anzeigename</span><input value={c.name} placeholder={CORE_FALLBACK[cid].name} onChange={(ev) => up('name', ev.target.value)} /></label>
                <label className="field"><span>Quelle in OBS</span><input value={c.obs_source} placeholder={CORE_FALLBACK[cid].obs_source} onChange={(ev) => up('obs_source', ev.target.value)} />
                  <span className="hint">Wird beim Anlegen in OBS in die ISO-Szene gelegt, wenn es sie gibt (kein Platzhalter).</span></label>
                <label className="field"><span>Lautstärke im Clip ({Math.round(vol * 100)} %)</span>
                  <input type="range" min={0} max={game ? 1 : 2} step={0.05} value={vol}
                    onChange={(ev) => (game ? set('render.game_volume', Number(ev.target.value)) : up('volume', Number(ev.target.value)))} /></label>
                <label className="switch" title="Bild wird nicht genutzt: keine Layouts mit dieser Spur, Source Record sendet nur ein Mini-Bild">
                  <input type="checkbox" checked={c.audio_only} onChange={(ev) => up('audio_only', ev.target.checked)} />Nur Ton (Audio-ISO)</label>
                <label className="switch"><input type="checkbox" checked={c.mix} onChange={(ev) => up('mix', ev.target.checked)} />Ton in Clips mischen</label>
                <label className="switch"><input type="checkbox" checked={c.transcribe} onChange={(ev) => up('transcribe', ev.target.checked)} />Live transkribieren</label>
                {c.transcribe && <label className="field"><span>Sprechername im Transkript{cid === 'facecam' ? ' (Hauptsprecher)' : ''}</span>
                  <input value={c.speaker} placeholder={CORE_FALLBACK[cid].speaker} onChange={(ev) => up('speaker', ev.target.value)} />
                  {cid === 'facecam' && <span className="hint">Untertitel in Hauptfarbe, Sprachbefehle („Clip das“) gelten nur für diesen Sprecher. Bereits transkribierte Wörter behalten den alten Namen.</span>}</label>}
              </div>
            </div>
          );
        })}
        {extras.map((e, i) => (
          <div key={e.id} className="iso-row card" style={{ background: 'var(--surface-low)' }}>
            <div className="row">
              <span className="ms" aria-hidden>{e.audio_only ? 'mic' : 'videocam'}</span>
              <span className="grow"><b>{e.name}</b> <span className="mono small muted">/{e.id}</span></span>
              <span className={`chip${e.audio_only ? ' selected' : ''}`} style={{ height: 24 }}>{e.audio_only ? 'nur Ton' : 'Bild + Ton'}</span>
              <button className="icon-btn" aria-label={`${e.name} entfernen`} onClick={() => set('tracks.extra', extras.filter((_, j) => j !== i))}><span className="ms">delete</span></button>
            </div>
            <div className="iso-grid">
              <label className="field"><span>Anzeigename</span><input value={e.name} onChange={(ev) => upd(i, { name: ev.target.value })} /></label>
              <label className="field"><span>Quelle in OBS</span><input value={e.obs_source} onChange={(ev) => upd(i, { obs_source: ev.target.value })} />
                <span className="hint">Name der OBS-Quelle; fehlt sie, legt die Szenensammlung einen Platzhalter an.</span></label>
              <label className="field"><span>OBS-Audiospur</span>
                <select value={e.audio_track} onChange={(ev) => upd(i, { audio_track: Number(ev.target.value) })}>
                  {e.audio_track === 0 && <option value={0}>automatisch (nächste freie: {freeTrack ? `Spur ${freeTrack}` : 'keine'})</option>}
                  {[1, 5, 6, 2, 3, 4].map((t) => <option key={t} value={t} disabled={t !== e.audio_track && t > 1 && used.has(t)}>
                    {t === 1 ? 'Spur 1 (Stream-Mix)' : `Spur ${t}${t !== e.audio_track && used.has(t) ? ' – belegt' : ''}`}</option>)}
                </select></label>
              <label className="field"><span>Lautstärke im Clip ({Math.round(e.volume * 100)} %)</span>
                <input type="range" min={0} max={2} step={0.05} value={e.volume} onChange={(ev) => upd(i, { volume: Number(ev.target.value) })} /></label>
              <label className="switch"><input type="checkbox" checked={e.audio_only} onChange={(ev) => upd(i, { audio_only: ev.target.checked })} />Nur Ton (Audio-ISO)</label>
              <label className="switch"><input type="checkbox" checked={e.mix} onChange={(ev) => upd(i, { mix: ev.target.checked })} />Ton in Clips mischen</label>
              <label className="switch"><input type="checkbox" checked={e.transcribe} onChange={(ev) => upd(i, { transcribe: ev.target.checked })} />Live transkribieren</label>
              {e.transcribe && <label className="field"><span>Sprechername im Transkript</span><input value={e.speaker} onChange={(ev) => upd(i, { speaker: ev.target.value })} /></label>}
            </div>
          </div>
        ))}
      </div>
      <div className="row" style={{ alignItems: 'flex-end' }}>
        <label className="field" style={{ maxWidth: 280 }}><span>Neue ISO-Spur</span>
          <input placeholder="z. B. Kamera 2 oder Mikro Gast" value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label className="switch" style={{ marginBottom: 10 }}><input type="checkbox" checked={audioOnly} onChange={(e) => setAudioOnly(e.target.checked)} />Nur Ton</label>
        <button className="btn tonal" style={{ marginBottom: 4 }} disabled={id.length < 2 || taken.has(id) || !freeTrack} onClick={add}><span className="ms">add</span>ISO anlegen</button>
      </div>
      <span className="hint">
        {id && taken.has(id) ? `„${id}“ gibt es schon.` : id ? `Empfangspfad: /${id}` : ''}
        {!freeTrack && ' OBS hat nur 6 Audiospuren – für weitere ISOs bei einer vorhandenen ISO Spur 1 wählen.'}
      </span>
    </section>
  );
}

function ObsExport({ ready, extras, unsaved }: { ready: boolean; extras: number; unsaved: boolean }) {
  const [platform, setPlatform] = useState('mac');
  const [codec, setCodec] = useState('hevc');
  const [canvas, setCanvas] = useState('1080');
  const c = platform === 'windows' ? 'h264' : codec;
  const url = (iso: boolean) => `/api/obs/export?canvas=${canvas}&platform=${platform}&codec=${c}${iso ? '&iso=1' : ''}`;
  const off = !ready || unsaved;
  return (
    <div className="list">
      <ObsDirect disabled={off} />
      <span className="label" style={{ marginTop: 8 }}>OBS-Szenensammlung erzeugen</span>
      <div className="iso-grid">
        <label className="field"><span>Streaming-PC</span>
          <select value={platform} onChange={(e) => setPlatform(e.target.value)}><option value="mac">Mac (VideoToolbox)</option><option value="windows">Windows (NVENC)</option></select></label>
        <label className="field"><span>ISO-Codec</span>
          <select value={c} disabled={platform === 'windows'} onChange={(e) => setCodec(e.target.value)}><option value="hevc">H.265 / HEVC</option><option value="h264">H.264</option></select></label>
        <label className="field"><span>Canvas</span>
          <select value={canvas} onChange={(e) => setCanvas(e.target.value)}><option value="1080">1080p</option><option value="1440">1440p</option></select></label>
      </div>
      <div className="row">
        <a className={`btn${off ? ' disabled' : ''}`} href={url(true)}><span className="ms">download</span>Nur ISO-Szenen ({3 + extras})</a>
        <a className={`btn tonal${off ? ' disabled' : ''}`} href={url(false)}><span className="ms">download</span>Komplett mit Live-Szenen & Profil</a>
      </div>
      <span className="hint">
        {unsaved ? 'Erst speichern – die Sammlung enthält die gespeicherten ISO-Spuren. ' : ''}
        Mit der IP dieses Mac Mini und dem Empfangs-Passwort. Import: OBS → Szenensammlung → Importieren.
        OBS zeigt immer nur eine Szenensammlung: „Nur ISO-Szenen“ eignet sich als Vorlage oder für ein zweites OBS – für den Alltag die komplette Sammlung nehmen.
      </span>
    </div>
  );
}

// ISO-Szenen direkt im laufenden OBS anlegen: erst Plan holen (nur lesen), anzeigen, nach Bestätigung ausführen
interface IsoPlan { info: { platform: string; obs: string; canvas: string; encoder: string; hints?: string[] }; steps: { text: string }[]; done: string[] }
function ObsDirect({ disabled }: { disabled: boolean }) {
  const [state, setState] = useState<null | 'loading' | 'applying' | { plan: IsoPlan; result?: IsoPlan } | { error: string }>(null);
  const call = async (method: 'GET' | 'POST') => {
    const r = await fetch('/api/obs/iso-setup', { method });
    const j = await r.json();
    if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail));
    return j as IsoPlan;
  };
  const check = async () => {
    setState('loading');
    try { setState({ plan: await call('GET') }); } catch (e) { setState({ error: String((e as Error).message ?? e) }); }
  };
  const run = async (plan: IsoPlan) => {
    setState('applying');
    try { setState({ plan, result: await call('POST') }); } catch (e) { setState({ error: String((e as Error).message ?? e) }); }
  };
  const busy = state === 'loading' || state === 'applying';
  return (
    <div className="list">
      <span className="label" style={{ marginTop: 8 }}>ISO-Szenen direkt in OBS anlegen</span>
      <button className="btn" style={{ alignSelf: 'flex-start' }} disabled={disabled || busy} onClick={check}>
        <span className={`ms${busy ? ' spin' : ''}`}>{busy ? 'progress_activity' : 'add_to_queue'}</span>
        {state === 'loading' ? 'Prüfe OBS …' : state === 'applying' ? 'Lege an …' : 'In OBS anlegen'}
      </button>
      <span className="hint">Über die WebSocket-Verbindung zum Streaming-PC: legt fehlende ISO-Szenen, Quellen und Source-Record-Filter an. Zeigt vorher, was sich ändert; löscht nie etwas.
        Die ISOs nehmen den Ton ihrer eigenen Szene auf – so bleibt er richtig, egal welche Szene gerade live ist.</span>
      {state && typeof state === 'object' && 'error' in state && <div className="test-result bad"><span className="ms">error</span>{state.error}</div>}
      {state && typeof state === 'object' && 'plan' in state && !state.result && (
        <div className="scrim" onClick={() => setState(null)}>
          <div className="dialog" role="dialog" aria-label="Änderungen in OBS" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 560 }}>
            <h2>ISO-Szenen in OBS anlegen</h2>
            <p className="small muted">OBS {state.plan.info.obs} · {state.plan.info.platform === 'mac' ? 'Mac' : 'Windows'} · Canvas {state.plan.info.canvas} · Encoder {state.plan.info.encoder}</p>
            {state.plan.steps.length ? (
              <ol className="obs-steps">{state.plan.steps.map((st, i) => <li key={i}>{st.text}</li>)}</ol>
            ) : <p>Alles schon eingerichtet – nichts zu tun.</p>}
            {!!state.plan.info.hints?.length && <ul className="small muted" style={{ margin: 0 }}>{state.plan.info.hints.map((h, i) => <li key={i}>{h}</li>)}</ul>}
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button className="btn text" onClick={() => setState(null)}>{state.plan.steps.length ? 'Abbrechen' : 'Schließen'}</button>
              {state.plan.steps.length > 0 && <button className="btn" onClick={() => run(state.plan)}><span className="ms">check</span>{state.plan.steps.length} Änderungen ausführen</button>}
            </div>
          </div>
        </div>
      )}
      {state && typeof state === 'object' && 'result' in state && state.result && (
        <div className="test-result ok"><span className="ms">check_circle</span>
          {state.result.done.length ? `${state.result.done.length} Änderungen in OBS ausgeführt. Platzhalter-Quellen in OBS noch auf das richtige Gerät stellen.` : 'Alles schon eingerichtet.'}</div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- Twitch verbinden (Gerätecode)
type TwLogin = null | 'starting' | { code: string; url: string; until: number; interval: number } | { done: string; warning?: string } | { error: string };
function TwitchConnect({ ready, unsaved }: { ready: boolean; unsaved: boolean }) {
  const [st, setSt] = useState<TwLogin>(null);
  const start = async () => {
    setSt('starting');
    try {
      const r = await fetch('/api/twitch/login', { method: 'POST' });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail ?? 'Fehler');
      setSt({ code: j.user_code, url: j.verification_uri, until: Date.now() + j.expires_in * 1000, interval: j.interval });
    } catch (e) { setSt({ error: (e as Error).message }); }
  };
  const waiting = st && typeof st === 'object' && 'code' in st ? st : null;
  useEffect(() => {
    if (!waiting) return;
    let stop = false;
    const tick = async () => {
      if (stop) return;
      try {
        const r = await fetch('/api/twitch/login');
        const j = await r.json();
        if (!r.ok) throw new Error(j.detail ?? 'Fehler');
        if (j.state === 'ok') {
          setSt({ done: j.login, warning: j.warning });
          setTimeout(() => location.reload(), 6000);   // ClipIt startet neu
          return;
        }
      } catch (e) { setSt({ error: (e as Error).message }); return; }
      if (Date.now() < waiting.until) setTimeout(tick, Math.max(2, waiting.interval) * 1000);
      else setSt({ error: 'Code abgelaufen – bitte neu starten' });
    };
    const t = setTimeout(tick, Math.max(2, waiting.interval) * 1000);
    return () => { stop = true; clearTimeout(t); };
  }, [waiting]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="list">
      <span className="label">Konto verbinden</span>
      {!waiting && !(st && typeof st === 'object' && 'done' in st) && (
        <button className="btn" style={{ alignSelf: 'flex-start' }} disabled={!ready || unsaved || st === 'starting'} onClick={start}>
          <span className="ms">link</span>{st === 'starting' ? 'Frage Code an …' : 'Mit Twitch verbinden'}</button>
      )}
      {waiting && (
        <div className="card" style={{ background: 'var(--surface-low)' }}>
          <p style={{ margin: 0 }}>1. <a href={waiting.url.includes('device-code=') ? waiting.url : `${waiting.url}?device-code=${waiting.code}`} target="_blank" rel="noreferrer">twitch.tv/activate</a> öffnen – auf diesem oder einem anderen Gerät</p>
          <p style={{ margin: '6px 0' }}>2. Mit dem <b>Streamer-Konto</b> anmelden und diesen Code bestätigen:</p>
          <div className="mono" style={{ fontSize: 28, letterSpacing: 4, fontWeight: 700 }}>{waiting.code}</div>
          <span className="hint"><span className="ms spin" style={{ fontSize: 14 }}>progress_activity</span> Warte auf Bestätigung … ClipIt speichert den Zugang danach selbst und startet kurz neu.</span>
        </div>
      )}
      {st && typeof st === 'object' && 'done' in st && (
        <div className="test-result ok"><span className="ms">check_circle</span>Verbunden{st.done ? ` als ${st.done}` : ''} – ClipIt startet neu …{st.warning ? ` ${st.warning}` : ''}</div>
      )}
      {st && typeof st === 'object' && 'error' in st && <div className="test-result bad"><span className="ms">error</span>{st.error}</div>}
      <span className="hint">
        {!ready ? 'Erst Client-ID und Client-Secret eintragen und speichern. ' : unsaved ? 'Erst speichern. ' : ''}
        Die Twitch-App braucht keine Weiterleitungsadresse dafür. Ein bereits eingetragener Refresh-Token wird ersetzt.
      </span>
    </div>
  );
}
