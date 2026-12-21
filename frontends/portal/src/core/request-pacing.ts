import {CLOCK,VERSION} from './refresh-versions';
// Share one clock across PortalApi instances for each server and transport.
// Only combine adjacent reads with identical account and attribution headers.
type Options = Omit<RequestInit, 'headers' | 'signal'> & {headers: Record<string, string>; signal: AbortSignal};
type Pending = {
  path: string; options: Options; single: boolean;
  resolve: (response: Response) => void; reject: (error: unknown) => void;
};
const clocks = new WeakMap<typeof fetch, Map<string, RequestClock>>();
const retryDelay = () => new Promise(resolve => setTimeout(resolve, 1000 + Math.random() * 250));

export function enablePacing(fetcher: typeof fetch, base: string) {
  let servers = clocks.get(fetcher);
  if (!servers) clocks.set(fetcher, servers = new Map());
  if (!servers.has(base)) servers.set(base, new RequestClock(fetcher, base));
}

export async function pacedFetch(fetcher: typeof fetch, base: string, path: string, options: Options) {
  const clock = clocks.get(fetcher)?.get(base);
  const response = await (clock ? clock.enqueue(path, options) : fetcher(base + path, options));
  // Only retry a rejected admission (before the endpoint ran), never an
  // ambiguous write failure or an endpoint's own application rate limit.
  if ((clock || options.method === 'GET') && response.status === 429 && response.headers.get('X-BuildPlay-Busy') === '1') {
    await retryDelay();
    return clock ? clock.enqueue(path, options, true) : fetcher(base + path, options);
  }
  return response;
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

  enqueue(path: string, options: Options, single = false): Promise<Response> {
    return new Promise((resolve, reject) => {
      if (options.signal.aborted || this.pending.length >= 100) {
        if (!options.signal.aborted) this.overflow = true;
        reject(new TypeError('Request cancelled or queue full'));
        return;
      }
      this.pending.push({path, options, single, resolve, reject});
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
    const first = this.pending.shift();
    if (!first) return;
    const group = [first];
    if (eligible(first)) {
      let length = first.path.length;
      const headers = groupHeaders(first);
      while (group.length < 10 && this.pending.length) {
        const item = this.pending[0];
        length += item.path.length;
        if (length > 1800 || !eligible(item) || groupHeaders(item) !== headers) break;
        group.push(this.pending.shift()!);
      }
    }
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
        else if (row.status === 413) this.enqueue(item.path, item.options, true).then(item.resolve, item.reject);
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
