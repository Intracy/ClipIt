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
  files: { config: string; env: string };
}

type Field =
  | { k: string; label: string; type: 'text' | 'number' | 'bool' | 'list' | 'url'; help?: string; step?: number; min?: number; max?: number }
  | { k: string; label: string; type: 'select'; options: [string, string][]; help?: string }
  | { k: string; label: string; type: 'secret'; help?: string };

interface Section { id: string; title: string; icon: string; intro?: string; test?: string; fields: Field[]; extra?: 'stream-deck' | 'obs' | 'prices' | 'emotes' | 'discover' }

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
    intro: 'Der Windows-PC mit OBS. Über diese Adresse steuert ClipIt OBS (Sync-Blitz, Szenen) und prüft die Verbindung.',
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
      { k: 'claude.vision_qa', label: 'Sichtprüfung der fertigen Clips (3 Standbilder)', type: 'bool' },
    ],
  },
  {
    id: 'twitch', title: 'Twitch', icon: 'live_tv', test: 'twitch', fields: [
      { k: 'twitch.broadcaster_login', label: 'Kanalname', type: 'text' },
      { k: '$TWITCH_CLIENT_ID', label: 'Client-ID', type: 'secret' },
      { k: '$TWITCH_CLIENT_SECRET', label: 'Client-Secret', type: 'secret' },
      { k: '$TWITCH_REFRESH_TOKEN', label: 'Refresh-Token', type: 'secret', help: 'Mit der Twitch CLI erzeugen – Anleitung in docs/06-twitch.md.' },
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
      { k: 'archive.combine', label: 'Pro Spur eine durchgehende Videodatei archivieren', type: 'bool', help: 'Verlustfrei aus den 10-s-Segmenten zusammengefügt. Bei einer Unterbrechung entsteht ab dort eine zweite Datei. Aus = Einzelsegmente.' },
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
      const opts = f.options.some(([o]) => o === v) ? f.options : [...f.options, [String(v), String(v)] as [string, string]];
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
    if (s.extra === 'obs') return (
      <div className="list">
        <label className="field">
          <span>Empfangs-Passwort {data.mediamtx.password_set ? <span className="chip ok" style={{ height: 22 }}>gesetzt</span> : <span className="chip wait" style={{ height: 22 }}>fehlt</span>}</span>
          <input type="password" autoComplete="new-password" placeholder="unverändert" value={mtxPw} onChange={(e) => setMtxPw(e.target.value)} />
          <span className="hint">6–64 Zeichen, nur Buchstaben, Ziffern und . _ ~ - · gespeichert in {data.mediamtx.path}</span>
        </label>
        <button className="btn text" style={{ alignSelf: 'flex-start' }} onClick={() => setMtxPw(randomKey())}><span className="ms">casino</span>Zufälliges Passwort</button>
        <span className="label" style={{ marginTop: 8 }}>OBS-Szenensammlung & Profil herunterladen</span>
        <div className="row">
          <a className={`btn tonal${data.mediamtx.password_set ? '' : ' disabled'}`} href="/api/obs/export?canvas=1440"><span className="ms">download</span>1440p</a>
          <a className={`btn tonal${data.mediamtx.password_set ? '' : ' disabled'}`} href="/api/obs/export?canvas=1080"><span className="ms">download</span>1080p</a>
        </div>
        <span className="hint">Mit IP {draft.server.public_host} und dem gespeicherten Passwort. Import: OBS → Profil/Szenensammlung → Importieren.</span>
      </div>
    );
    if (s.extra === 'prices') {
      const models = Array.from(new Set([draft.claude.model_live, draft.claude.model_final]));
      return (
        <div className="list">
          <span className="label">Preise in US-$ pro Million Tokens (für Kostenanzeige und Tageslimit)</span>
          {models.map((m: string) => {
            const p: number[] = draft.claude.prices?.[m] ?? [0, 0];
            const upd = (i: number, val: number) => { const n = [...p]; n[i] = val; set('claude.prices', { ...(draft.claude.prices ?? {}), [m]: n }); };
            return (
              <div key={m} className="row" style={{ flexWrap: 'nowrap' }}>
                <span className="mono small grow">{m}</span>
                <label className="field" style={{ width: 110 }}><span>Eingabe</span><input type="number" step={0.01} value={p[0]} onChange={(e) => upd(0, Number(e.target.value))} /></label>
                <label className="field" style={{ width: 110 }}><span>Ausgabe</span><input type="number" step={0.01} value={p[1]} onChange={(e) => upd(1, Number(e.target.value))} /></label>
              </div>
            );
          })}
          <span className="hint">Aktuelle Preise: platform.claude.com → Pricing (z. B. Haiku 5.5: 0,10 / 0,50 · Sonnet 5.5: 2 / 10).</span>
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
