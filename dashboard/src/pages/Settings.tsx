// Übersicht der Einstellungen (nur lesen). Geändert wird in ~/ClipIt/clipit.toml, danach Dienst neu starten.
import { api } from '../api';
import { TopBar } from '../App';
import { useAsync } from '../store';

type Section = Record<string, unknown>;

const LABELS: Record<string, string> = {
  paths: 'Ordner', tracks: 'Spuren (MediaMTX-Pfade)', stream: 'Stream', transcribe: 'Transkription', claude: 'Claude',
  moment: 'Momente (Stream Deck, Sprachbefehl)', render: 'Render', resolve: 'DaVinci Resolve', twitch: 'Twitch',
  obs: 'OBS', notify: 'Push', server: 'Dashboard', layouts: 'Layout-Presets', mediamtx: 'MediaMTX',
};

function Value({ v }: { v: unknown }) {
  if (Array.isArray(v)) return <span className="mono">{v.map((x) => (typeof x === 'number' ? x : String(x))).join(', ') || '–'}</span>;
  if (typeof v === 'boolean') return <span className={`chip ${v ? 'ok' : 'wait'}`}>{v ? 'an' : 'aus'}</span>;
  if (v && typeof v === 'object') return <Table data={v as Section} />;
  return <span className="mono">{v === '' || v == null ? '–' : String(v)}</span>;
}

function Table({ data }: { data: Section }) {
  return (
    <table className="tbl">
      <tbody>
        {Object.entries(data).map(([k, v]) => (
          <tr key={k}><td className="muted" style={{ width: '38%' }}>{k}</td><td><Value v={v} /></td></tr>
        ))}
      </tbody>
    </table>
  );
}

export function SettingsPage() {
  const [cfg] = useAsync(() => api.config(), []);
  const origin = location.origin;
  return (
    <>
      <TopBar title="Setup" />
      <div className="page">
        <section className="card glow">
          <span className="label">Stream Deck</span>
          <div>Aktion „Website“ (Im Hintergrund öffnen) mit dieser Adresse:</div>
          <code className="mono" style={{ wordBreak: 'break-all' }}>{origin}/api/trigger/deck?key=&lt;trigger_key aus clipit.toml&gt;</code>
          <div className="small muted">Mehr in docs/05-stream-deck.md. Ändern der Werte unten: ~/ClipIt/clipit.toml bearbeiten und „launchctl kickstart -k gui/$UID/de.uemedia.clipit“.</div>
        </section>
        <div className="grid-2">
          {cfg && Object.entries(cfg).map(([k, v]) => (
            <section key={k} className="card">
              <span className="label">{LABELS[k] ?? k}</span>
              <Value v={v} />
            </section>
          ))}
        </div>
      </div>
    </>
  );
}
