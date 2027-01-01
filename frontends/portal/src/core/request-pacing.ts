import {CLOCK,VERSION} from './refresh-versions';
// Share one clock across PortalApi instances for each server and transport.
// Only combine adjacent reads with identical account and attribution headers.
type Options = Omit<RequestInit, 'headers' | 'signal'> & {headers: Record<string, string>; signal: AbortSignal};
export type RequestPriority = boolean | {foreground: boolean} | 'catalog';
const isForeground = (priority: RequestPriority) => typeof priority === 'object' ? priority.foreground : priority === true;
type Pending = {
  path: string; options: Options; single: boolean; priority: RequestPriority;
  resolve: (response: Response) => void; reject: (error: unknown) => void;
};
const clocks = new WeakMap<typeof fetch, Map<string, RequestClock>>();
const QUEUE_LIMIT = 100;
const PRIORITY_QUEUE_RESERVE = 8;
const GAMEPLAY_RETRY_HEADER = 'X-BuildPlay-Gameplay-Retry';
const GAMEPLAY_RETRY_ALERT_MS = 5000;
export function gameplayMatchId(method: string, path: string) {
  const pathname = path.split('?', 1)[0];
  if (method === 'GET') return /^\/(?:v2\/)?matches\/([^/]+)(?:\/(?:game|history|moves))?$/.exec(pathname)?.[1];
  if (method === 'POST') return /^\/matches\/([^/]+)\/(?:moves|join|ready|start|rematch)$/.exec(pathname)?.[1];
}

export function admissionBusy(response: Response) {
  return (response.status === 429 || response.status === 503) && response.headers.get('X-BuildPlay-Busy') === '1';
}

export function retryAfterMs(response: Response) {
  const header = response.headers.get('Retry-After');
  if (header && /^\d+$/.test(header)) return Number(header) * 1000;
  const date = header ? Date.parse(header) : NaN;
  return Number.isFinite(date) ? Math.max(0, date - Date.now()) : 1000;
}

function waitForRetry(ms: number, signal: AbortSignal) {
  if (signal.aborted) return Promise.resolve(false);
  return new Promise<boolean>(resolve => {
    const cancelled = () => { clearTimeout(timer); resolve(false); };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancelled);
      resolve(true);
    }, ms);
    signal.addEventListener('abort', cancelled, {once: true});
  });
}

export function enablePacing(fetcher: typeof fetch, base: string) {
  let servers = clocks.get(fetcher);
  if (!servers) clocks.set(fetcher, servers = new Map());
  if (!servers.has(base)) servers.set(base, new RequestClock(fetcher, base));
}

export async function pacedFetch(fetcher: typeof fetch, base: string, path: string, options: Options,
    priority: RequestPriority = false, gameplayRetry?: (active: boolean) => void) {
  const clock = clocks.get(fetcher)?.get(base);
  const gameplay = Boolean(gameplayMatchId(options.method ?? 'GET', path));
  const foreground = (gameplay && (options.method === 'POST' || Boolean(gameplayRetry))) || priority;
  const send = (single: boolean, retry?: string) => {
    const outgoing = retry ? {...options, headers: {...options.headers, [GAMEPLAY_RETRY_HEADER]: retry}} : options;
    return clock ? clock.enqueue(path, outgoing, single, foreground) : fetcher(base + path, outgoing);
  };
  let response = await send(false);
  // Only retry a rejected admission (before the endpoint ran), never an
  // ambiguous write failure or an endpoint's own application rate limit.
  if (!admissionBusy(response) || (!gameplay && !(clock || options.method === 'GET'))) return response;
  if (!gameplay && response.status !== 429) return response;
  gameplayRetry?.(true);
  const firstRefusal = gameplay && isForeground(foreground) ? response.headers.get('X-BuildPlay-Retry-Receipt') : null;
  const receipt = firstRefusal && /^[a-f0-9]{16}$/.test(firstRefusal) ? firstRefusal : null;
  const started = performance.now();
  let attempts = 0, reported = false;
  const reportValue = () => `${receipt}:${attempts}:${Math.min(99999,Math.floor(performance.now() - started))}`;
  const reportWait = () => {
    if (!receipt || reported || performance.now() - started <= GAMEPLAY_RETRY_ALERT_MS) return;
    reported = true;
    // A long Retry-After or a stalled in-flight retry may leave no next
    // gameplay request to carry the measurement. Keep the receipt in the
    // header and send an empty JSON object for client-error observers.
    void Promise.resolve().then(() => fetcher(base + '/client-errors', {
      method: 'POST', credentials: 'omit', keepalive: true, body: '{}',
      headers: {'Content-Type': 'application/json', 'X-Visitor-Id': options.headers['X-Visitor-Id'] ?? '',
        [GAMEPLAY_RETRY_HEADER]: reportValue()},
    })).catch(() => {});
  };
  const alertTimer = receipt ? setTimeout(reportWait,GAMEPLAY_RETRY_ALERT_MS + 10) : undefined;
  try {
    const retries = gameplay ? 3 : 1;
    for (let attempt = 0; attempt < retries && admissionBusy(response); attempt++) {
      const delay = Math.max(retryAfterMs(response), 1000 * 2 ** attempt);
      if (!await waitForRetry(Math.min(delay + Math.random() * 250, 2_147_483_647), options.signal)) break;
      attempts++;
      response = await send(true,receipt ? reportValue() : undefined);
    }
    return response;
  } finally {
    clearTimeout(alertTimer);
    reportWait();
    gameplayRetry?.(false);
  }
}

function groupHeaders(row: Pending) {
  const {[VERSION]: _version, ...shared} = row.options.headers;
  return JSON.stringify(shared);
}

function eligible(row: Pending) {
  return !row.single && row.options.method === 'GET' && row.options.body === undefined
    && !row.options.headers['Idempotency-Key'] && row.options.headers['X-Link-Open'] === undefined
    && /^\/(?:users|games|matches|v2\/(?:users|games|matches)|messenger|friends)(?:[/?]|$)/.test(row.path)
    && !/[%#]|\/attachments\/|\/calls\/|\/cover(?:\?|$)/.test(row.path)
    && row.path.length <= 800;
}

class RequestClock {
  private pending: Pending[] = [];
  private next = 0;
  private overflow = false;
  private starting = false;
  private timer?: ReturnType<typeof setTimeout>;
  constructor(private fetcher: typeof fetch, private base: string) {}

  enqueue(path: string, options: Options, single = false, priority: RequestPriority = false): Promise<Response> {
    return new Promise((resolve, reject) => {
      const limit = QUEUE_LIMIT + (isForeground(priority) ? PRIORITY_QUEUE_RESERVE : 0);
      if (options.signal.aborted || this.pending.length >= limit) {
        if (!options.signal.aborted) this.overflow = true;
        reject(new TypeError('Request cancelled or queue full'));
        return;
      }
      this.pending.push({path, options, single, priority, resolve, reject});
      this.schedule();
    });
  }

  private schedule() {
    if (this.starting || this.timer !== undefined || !this.pending.length) return;
    const wait = this.next - performance.now();
    if (wait > 0) {
      this.timer = setTimeout(() => { this.timer = undefined; this.schedule(); }, Math.ceil(wait));
      return;
    }
    this.pending = this.pending.filter(item => {
      if (!item.options.signal.aborted) return true;
      item.reject(new TypeError('Request cancelled'));
      return false;
    });
    // An offline download can become necessary for a board while it is queued.
    const foreground = this.pending.findIndex(item => isForeground(item.priority));
    // The first catalog rows can share a send ahead of background refreshes.
    // Keep gameplay first and batch only adjacent reads at the chosen position.
    const start = foreground !== -1 ? foreground : Math.max(0, this.pending.findIndex(item => item.priority === 'catalog'));
    const first = this.pending[start];
    if (!first) return;
    const group = [first];
    if (foreground === -1 && eligible(first)) {
      let length = first.path.length;
      const headers = groupHeaders(first);
      while (group.length < 10 && start + group.length < this.pending.length) {
        const item = this.pending[start + group.length];
        if (first.priority === 'catalog' && item.priority !== 'catalog') break;
        length += item.path.length;
        if (length > 1800 || !eligible(item) || groupHeaders(item) !== headers) break;
        group.push(item);
      }
    }
    this.pending.splice(start, group.length);
    // Preparing a batch and starting the transport can take measurable time.
    // Start the gap after fetch has been called, without waiting for a reply.
    // A synchronous enqueue from the transport must respect that gap too.
    this.starting = true;
    void this.dispatch(group).catch(error => group.forEach(item => item.reject(error)));
    this.next = performance.now() + 100;
    this.starting = false;
    this.schedule();
  }

  private async dispatch(group: Pending[]) {
    const fetcher = this.fetcher;
    const first = group[0];
    // Piggyback a single fixed marker on the next scheduled send. Reporting
    // queue pressure must never create another request or expose its contents.
    if (this.overflow) {
      first.options = {...first.options, headers: {...first.options.headers, 'X-BuildPlay-Queue-Full': '1'}};
      this.overflow = false;
    }
    if (group.length === 1) {
      first.resolve(await fetcher(this.base + first.path, first.options));
      return;
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    const abort = () => {
      if (group.every(item => item.options.signal.aborted)) controller.abort();
    };
    for (const item of group) item.options.signal.addEventListener('abort', abort);
    try {
      const paths = encodeURIComponent(JSON.stringify(group.map(item => item.path)));
      const headers = {...first.options.headers};
      if (group.some(item=>item.options.headers[VERSION])) {
        headers[VERSION] = group.map(item=>item.options.headers[VERSION] ?? '-').join(',');
      }
      const response = await fetcher(this.base + '/batch?requests=' + paths, {...first.options, headers, signal: controller.signal});
      const body = await response.text();
      const versions = response.headers.get(VERSION)?.split(',');
      const clocks = response.headers.get(CLOCK)?.split(',');
      const rows = response.status === 204 ? group.map(()=>({status:204}))
        : response.ok ? JSON.parse(body) : group.map(() => ({status: response.status, body: {detail: 'Batch request failed'}}));
      if (!Array.isArray(rows) || rows.length !== group.length) throw new TypeError('Invalid batch response');
      group.forEach((item, index) => {
        const row = rows[index];
        if (item.options.signal.aborted) item.reject(new TypeError('Request cancelled'));
        else if (row.status === 413) this.enqueue(item.path, item.options, true, item.priority).then(item.resolve, item.reject);
        else {
          const headers:Record<string,string> = {};
          if (row.status === 429) headers['X-BuildPlay-Busy'] = '1';
          const version = versions?.[index]?.trim(), clock = clocks?.[index]?.trim();
          if (version && version !== '-') headers[VERSION] = version;
          if (clock && clock !== '-') headers[CLOCK] = clock;
          item.resolve(new Response(row.status === 204 ? null : JSON.stringify(row.body), {status:row.status,headers}));
        }
      });
    } finally {
      clearTimeout(timeout);
      for (const item of group) item.options.signal.removeEventListener('abort', abort);
    }
  }
}
