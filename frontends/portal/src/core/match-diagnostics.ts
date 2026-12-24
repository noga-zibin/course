const KEY = 'buildplay.match-diagnostics.v1';
const LIMIT = 24;
const TTL = 24 * 60 * 60 * 1000;
const kinds = ['match_enter', 'match_leave', 'chat_open_requested', 'chat_close_requested',
  'chat_open', 'chat_closed', 'app_active', 'app_inactive', 'app_background', 'foreground_tick'] as const;
type Kind = typeof kinds[number];
type Breadcrumb = {at: number; kind: Kind};
type Storage = {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
  removeItem(key: string): Promise<void>;
};

export function matchDiagnosticScope(base: string, account?: string) {
  if (!account) return null;
  try {
    const url = new URL(base);
    if (url.protocol !== 'https:' && url.protocol !== 'http:') return null;
    const owner = JSON.stringify([url.origin, account]);
    return owner.length <= 1024 ? owner : null;
  }
  catch { return null; }
}

export function createMatchDiagnostics(storage: Storage, now = Date.now) {
  let scope: string | null = null;
  let current: Breadcrumb[] = [], previous: Breadcrumb[] = [];
  let generation = 0, dirty = false, writing = false;
  let initial: Promise<void> | undefined;
  const fresh = (entry: Breadcrumb) => Number.isSafeInteger(entry.at) && entry.at <= now() && now() - entry.at < TTL;

  async function flush() {
    if (writing) return;
    writing = true;
    try {
      await initial;
      while (dirty) {
        dirty = false;
        current = current.filter(fresh);
        if (scope && current.length) await storage.setItem(KEY, JSON.stringify({scope, entries: current})).catch(() => {});
        else await storage.removeItem(KEY).catch(() => {});
      }
    } finally { writing = false; }
  }

  return {
    setScope(next: string | null) {
      if (initial && scope === next) return;
      scope = next;
      current = []; previous = [];
      const revision = ++generation;
      initial ??= storage.getItem(KEY).then(raw => {
        if (!raw || raw.length > 4096 || !next || revision !== generation) return;
        const saved = JSON.parse(raw);
        if (saved?.scope !== next || !Array.isArray(saved.entries)) return;
        previous = saved.entries.slice(-LIMIT).flatMap((entry: Breadcrumb | null) =>
          entry && kinds.includes(entry.kind) && fresh(entry) ? [{at: entry.at, kind: entry.kind}] : []);
      }).catch(() => {});
      dirty = true;
      return flush();
    },
    record(owner: string | null, kind: Kind) {
      if (!owner || owner !== scope) return;
      if (kind === 'foreground_tick' && current.at(-1)?.kind === kind) current.pop();
      current.push({at: now(), kind});
      if (current.length > LIMIT) current.shift();
      dirty = true;
      return flush();
    },
    previousRun(owner: string | null) {
      return owner && owner === scope ? previous.filter(fresh) : [];
    },
  };
}
