import type { CSSProperties } from 'react';
// Typen und Zugriffe auf die ClipIt-API (director/src/clipit/api/app.py)

export type Status = 'pending' | 'rendering' | 'ready' | 'failed' | 'approved' | 'rejected' | 'published';
export type Source = 'auto' | 'final' | 'deck' | 'voice' | 'viewer' | 'chat' | 'manual';
export type Layout = 'split' | 'facecam' | 'game';

export interface Range { start: number; end: number }
export interface CaptionWord { t0: number; t1: number; text: string; speaker: string }
export interface Word extends CaptionWord { track: string; prob: number }
export interface Signal { t: number; kind: string; value: number; note: string }

export interface Clip {
  id: string;
  stream_id: string;
  version: number;
  source: Source;
  status: Status;
  created_at: number;
  main: Range;
  cold_open: Range | null;
  layout: Layout;
  preset: string;
  facecam_crop: number[] | null;
  game_crop: number[] | null;
  panel_tracks: Record<string, string>;
  title: string;
  hook_text: string;
  score: number;
  reason: string;
  captions: CaptionWord[];
  captions_enabled: boolean;
  speaker_colors: boolean;
  caption_font: string | null;
  caption_max_chars: number | null;
  output: string | null;
  thumbnail: string | null;
  qa: { ok?: boolean; issues?: string[]; warnings?: string[]; duration?: number; lufs?: number | null };
  reject_reason: string | null;
  edited_in_resolve: boolean;
}

export interface Job { id: number; kind: string; label: string; status: string; progress: number; error: string }
export interface InputState {
  role: string; path: string; ready: boolean; since?: string | null; kbps?: number | null; bytes?: number;
  video?: { codec?: string; width?: number; height?: number; profile?: string; level?: string; fps?: number | null };
  audio?: { codec?: string; sample_rate?: number; channels?: number };
  sender?: string | null; protocol?: string | null; recording?: boolean; segment_age?: number | null;
  frames_error?: number; readers?: number; offset_ms?: number | null; preview?: boolean; preview_error?: string;
  name?: string; audio_only?: boolean; core?: boolean;
}

export interface LevelState { rms: number[]; peak: number[]; hold: number[]; clip: boolean; age: number | null; frame: number }

export interface TranscriptState {
  lag_s: number | null;           // Rückstand des Transkripts zum Live-Bild (Ende des letzten fertigen Segments)
  waiting: number;                // fertig aufgenommene Segmente, die noch auf Whisper warten
  tracks: Record<string, { lag_s: number | null; waiting: number }>;
  last_word_s: number | null;     // Sekunden seit dem letzten erkannten Wort (bei Stille groß – kein Fehler)
  segment_s: number;              // Segmentlänge = kleinstmöglicher Rückstand
}

export interface StatusData {
  t: number;
  stage: string;
  stream: { id: string; day: string; started: number; ended: number | null; game: string; preset: string } | null;
  system: {
    cpu: number; ram: number; ram_used_gb: number; ram_total_gb: number;
    disk: { used_gb?: number; free_gb?: number; percent?: number };
    gpu?: number; temp?: number; power_w?: number; net_in_mbit: number; net_out_mbit: number;
  };
  inputs: InputState[];
  offsets_ms: Record<string, number>;
  transcript_lag_s: number | null;
  transcript?: TranscriptState | null;
  main_speaker?: string;
  render_queue: number;
  jobs: Job[];
  clips: Record<Status, number>;
  review_open: number;
  cost_today_usd: number;
  budget_usd: number;
  obs: boolean;
  twitch: boolean;
  moments_waiting: number;
  connections: Connection[];
  chat: { rate: number; ratio: number; baseline_per_min: number; moods: Record<string, number>; top: string[] } | null;
}

export interface Connection {
  key: string; label: string; icon: string; section: string; interval_s: number;
  state: 'ok' | 'warn' | 'error' | 'off'; text: string; checked: number;
}

export interface EventItem { id?: number; t: number; level: string; text: string }

export interface StreamRow {
  id: string; day: string; started: number; ended: number | null; game: string; preset: string; archived: number;
  clips: number; approved: number; open: number; recordings_deleted: number | null;
}
export interface RecordingsInfo { local_bytes: number; nas_bytes: number; local_files: number; nas_files: number; nas_mounted: boolean; archived: boolean; live: boolean }

export class AuthError extends Error {}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: 'same-origin',
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
    ...init,
  });
  if (res.status === 401) throw new AuthError('PIN erforderlich');
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail ?? msg; } catch { /* leer */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body?: unknown) =>
  req<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  health: () => req<{ ok: boolean; pin: boolean }>('/api/health'),
  session: () => req<{ ok: boolean }>('/api/session'),
  login: (pin: string) => post<{ ok: boolean }>('/api/login', { pin }),
  status: () => req<StatusData>('/api/status'),
  events: () => req<EventItem[]>('/api/events'),
  clips: (q: { status?: Status[]; day?: string; stream?: string } = {}) => {
    const p = new URLSearchParams();
    if (q.status?.length) p.set('status', q.status.join(','));
    if (q.day) p.set('day', q.day);
    if (q.stream) p.set('stream', q.stream);
    return req<Clip[]>(`/api/clips?${p}`);
  },
  clip: (id: string) => req<Clip>(`/api/clips/${id}`),
  update: (id: string, changes: Partial<Clip>) =>
    req<Clip>(`/api/clips/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  approve: (id: string) => post<Clip>(`/api/clips/${id}/approve`),
  reject: (id: string, reason = '') => post<Clip>(`/api/clips/${id}/reject`, { reason }),
  rerender: (id: string) => post<Clip>(`/api/clips/${id}/rerender`),
  resolve: (id: string, render = false) => post<{ timeline?: string }>(`/api/clips/${id}/resolve?render=${render}`),
  context: (id: string) => req<ClipContext>(`/api/clips/${id}/context`),
  captionStyle: () => req<{ fonts: string[]; font: string; max_chars: number }>('/api/captions/style'),
  trigger: () => post<{ ok: boolean }>('/api/trigger/manual'),
  streams: () => req<StreamRow[]>('/api/streams'),
  archive: (id: string, force = false) => post<{ path: string }>(`/api/streams/${id}/archive?force=${force}`),
  recordings: (id: string) => req<RecordingsInfo>(`/api/streams/${id}/recordings`),
  deleteRecordings: (id: string) => req<{ files: number; bytes: number }>(`/api/streams/${id}/recordings`, { method: 'DELETE' }),
  finalPass: (id: string) => post<{ ok: boolean }>(`/api/streams/${id}/final`),
  endStream: (id: string) => post<{ ok: boolean }>(`/api/streams/${id}/end`),
  config: () => req<Record<string, unknown>>('/api/config'),
  moments: (stream = '') => req<MomentsData>(`/api/moments${stream ? `?stream=${encodeURIComponent(stream)}` : ''}`),
  momentClip: (id: number) => post<Clip>(`/api/moments/${id}/clip`),
};

export type MomentStatus = 'clip' | 'weak' | 'duplicate' | 'budget';
export interface Moment {
  id: number; stream_id: string; created: number; source: Clip['source'];
  start: number; end: number; offset: number; duration: number;
  score: number; title: string; hook_text: string; reason: string; layout: string; cold_open: boolean;
  status: MomentStatus; status_label: string; clip_id: string | null;
  transcript: { t: string; speaker: string; text: string }[];
}
export interface MomentsData {
  stream: string; live: boolean;
  streams: { id: string; game: string; started: number; count: number }[];
  moments: Moment[];
}
/** Farbe der Score-Anzeige: grau bei schwachen Momenten, je näher an der Clip-Schwelle desto
 *  wärmer, heller und leuchtender; ab der Schwelle grün mit vollem Leuchten. */
export function scoreStyle(score: number, threshold = 60): CSSProperties {
  if (score >= threshold) {
    return { background: 'hsla(140, 85%, 45%, 0.9)', borderColor: 'hsl(140, 90%, 65%)', color: '#04140a',
      fontWeight: 700, boxShadow: '0 0 14px hsla(140, 90%, 55%, 0.75)' };
  }
  const t = Math.min(1, Math.max(0, (score - 20) / (threshold - 20)));   // 0 bei ≤ 20, 1 kurz vor der Schwelle
  const e = t * t;                                                        // die letzten Punkte zählen am meisten
  const hue = 20 + 28 * t;                                                // Grau (entsättigt) → Orange → Gold
  return {
    background: `hsla(${hue}, ${5 + 90 * e}%, ${18 + 32 * e}%, ${0.8 + 0.15 * e})`,
    borderColor: `hsl(${hue}, ${8 + 92 * e}%, ${35 + 30 * e}%)`,
    color: e > 0.45 ? '#1a1000' : `hsl(${hue}, ${10 + 80 * t}%, ${72 + 13 * t}%)`,
    fontWeight: t > 0.6 ? 700 : 500,
    boxShadow: e > 0.05 ? `0 0 ${Math.round(14 * e)}px hsla(${hue}, 95%, 55%, ${0.7 * e})` : 'none',
  };
}

export const momentFrame = (m: Moment) => `/media/moment/${m.id}.jpg`;

export const clipVideo = (c: Clip) => `/media/clip/${c.id}?v=${c.version}`;
export const clipThumb = (c: Clip) => `/media/thumb/${c.id}?v=${c.version}`;
export const sourceVideo = (c: Clip, role = '') => `/api/clips/${c.id}/source.mp4${role ? `?role=${encodeURIComponent(role)}` : ''}`;
export interface ClipContext { t0: number; t1: number; words: Word[]; signals: Signal[]; video_tracks?: { role: string; name: string }[] }

export const dur = (c: Clip) =>
  (c.cold_open ? c.cold_open.end - c.cold_open.start : 0) + (c.main.end - c.main.start);

export const fmtDur = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
export const fmtClock = (t: number) => new Date(t * 1000).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

export const SOURCE_LABEL: Record<Source, { label: string; icon: string }> = {
  auto: { label: 'Automatisch', icon: 'auto_awesome' },
  final: { label: 'Endabgleich', icon: 'flag' },
  deck: { label: 'Stream Deck', icon: 'keyboard' },
  voice: { label: 'Sprachbefehl', icon: 'mic' },
  viewer: { label: 'Zuschauer-Clip', icon: 'group' },
  chat: { label: 'Chat-Ausbruch', icon: 'forum' },
  manual: { label: 'Manuell', icon: 'touch_app' },
};

export const STATUS_LABEL: Record<Status, string> = {
  pending: 'Wartet', rendering: 'Rendert', ready: 'Zum Review', failed: 'Fehler',
  approved: 'Freigegeben', rejected: 'Abgelehnt', published: 'Veröffentlicht',
};
