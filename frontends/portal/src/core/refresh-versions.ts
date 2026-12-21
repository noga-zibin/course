// These validators never replace authentication or a trip to the server.
// Cache immutable JSON, since the UI decorates some of the returned objects.
export const VERSION = 'X-BuildPlay-Version';
export const CLOCK = 'X-BuildPlay-Clock';
type Entry = {version:string; text:string};
const LIMIT = 6 * 1024 * 1024;

export class RefreshCache {
  private entries = new Map<string,Entry>();
  private size = 0;

  get(key:string) {
    const entry = this.entries.get(key);
    if (entry) {
      this.entries.delete(key);
      this.entries.set(key,entry);
    }
    return entry;
  }

  put(key:string, version:string, text:string) {
    if (!/^[a-f0-9]{32}$/.test(version) || text.length + key.length > LIMIT) return;
    const remove = (id:string) => {
      this.size -= id.length + this.entries.get(id)!.text.length;
      this.entries.delete(id);
    };
    if (this.entries.has(key)) remove(key);
    while (this.entries.size >= 96 || this.size + key.length + text.length > LIMIT) {
      remove(this.entries.keys().next().value!);
    }
    this.entries.set(key,{version,text});
    this.size += key.length + text.length;
  }
}

export function refreshable(method:string,path:string) {
  if (method === 'POST') return path === '/messenger/presence' || path === '/messenger/call-history';
  return method === 'GET' && /^\/(?:storage\/capabilities|auth\/config|(?:v2\/)?(?:users|matches|match-rows|games)|messenger\/(?:match-changes|inbox|rooms)|me\/feedback(?:-approvals)?)(?:[/?]|$)/.test(path);
}

// Only update platform clock fields. A game's state may contain arbitrary keys.
export function updateClock(path:string,value:any,clock:string) {
  const resource = path.split('?')[0];
  const rows = resource === '/v2/match-rows'
    ? Object.values(value as Record<string,{items:any[]}>).flatMap(page=>page.items)
    : resource === '/v2/matches' || resource === '/messenger/match-changes' ? value.items
    : Array.isArray(value) ? value : [value];
  for (const row of rows) if (row.server_time) row.server_time = clock;
}
