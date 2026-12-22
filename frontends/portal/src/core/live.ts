// One foreground connection for the Portal. Frames are hints only. Every
// subscriber rereads its own authorized resource using the normal HTTP path.
type Topic = 'board' | 'matches' | 'notifications' | 'chat' | 'build' | 'approvals' | 'presence' | 'calls';
type Listener = (changed: Set<string> | null) => void;
type Timer = ReturnType<typeof setTimeout>;
// A new multiplayer lobby is selected before its durable creation reaches
// the server. Keep the account subscription until the lobby is acknowledged.
export function liveMatchId(match?: {id:string; localMode?:string; cloud_pending?:boolean} | null) {
  return match?.localMode || match?.cloud_pending ? undefined : match?.id;
}

export const SAFETY_MS = 10_000;

export class LiveChannel {
  private listeners = new Set<Listener>();
  private connected = false;

  private status(value:boolean) {
    if (this.connected === value) return;
    this.connected = value;
    for (const listener of this.listeners) listener(null);
  }

  connect(base:string, ticket:()=>Promise<{token:string}>, open = (url:string)=>new WebSocket(url)) {
    let stopped = false, attempt = 0, socket:WebSocket|undefined;
    let retry:Timer, watchdog:Timer;
    const close = () => {
      clearTimeout(watchdog);
      const old = socket;
      socket = undefined;
      try { old?.close(); } catch { /* Native transport already gone. */ }
      this.status(false);
    };
    const failed = () => {
      close();
      if (stopped) return;
      const delay = Math.min(30_000, 1000 * 2 ** Math.min(attempt++,5));
      retry = setTimeout(start, delay + Math.random() * 500);
    };
    const start = async () => {
      try {
        const {token} = await ticket();
        if (stopped) return;
        if (!token) throw new Error('Missing live ticket');
        const current = socket = open(base.replace(/^http/, 'ws') + '/v2/live');
        watchdog = setTimeout(failed, 8000);
        current.onopen = () => {
          if (current !== socket) return;
          try { current.send(token); } catch { failed(); }
        };
        current.onmessage = event => {
          if (current !== socket || typeof event.data !== 'string') return;
          if (!this.connected && event.data !== 'ready') return failed();
          // A half-open mobile connection may never emit close. The server
          // sends a heartbeat after five quiet seconds.
          clearTimeout(watchdog);
          watchdog = setTimeout(failed, 12_000);
          if (event.data === 'ready') {
            attempt = 0;
            this.status(true);
          } else if (event.data !== 'ping') {
            const changes = new Set<string>(event.data.split(','));
            for (const listener of this.listeners) listener(changes);
          }
        };
        current.onerror = current.onclose = () => { if (current === socket) failed(); };
      } catch { if (!stopped) failed(); }
    };
    void start();
    return () => { stopped = true; clearTimeout(retry); close(); };
  }

  // An event during a read requests one trailing read. Never overlap refreshes
  // or discard a change just because an older request was already running.
  poll(topics:Topic[], read:()=>Promise<unknown>, fallback:number|(()=>number), initial = 0, batchMs = 0) {
    let stopped = false, busy = false, again = false, queued = false, timer:Timer;
    let initialPending = initial > 0;
    const fallbackDelay = () => typeof fallback === 'function' ? fallback() : fallback;
    const schedule = (ms:number) => {
      clearTimeout(timer);
      if (Number.isFinite(ms)) timer = setTimeout(run, ms);
    };
    const run = async () => {
      initialPending = false;
      queued = false;
      if (stopped) return;
      if (busy) { again = true; return; }
      busy = true;
      try { await read(); } catch { /* Keep the last good snapshot. */ }
      finally {
        busy = false;
        if (!stopped) {
          if (again) queueWake();
          else schedule(this.connected ? SAFETY_MS : fallbackDelay());
          again = false;
        }
      }
    };
    // A burst of turns can change the inbox and several badge counts.
    // Keep a fixed deadline from the first hint so later hints cannot
    // postpone the refresh indefinitely. Board subscribers remain immediate.
    const queueWake = () => {
      if (queued) return;
      queued = true;
      schedule(batchMs);
    };
    const wake:Listener = changes => {
      // The catalog and local boards have no live topics. Changing which
      // board the socket watches shouldn't reload the whole home screen.
      if (!topics.length) {
        if (!changes && !this.connected && !busy && !initialPending) schedule(fallbackDelay());
        return;
      }
      if (changes && !topics.some(topic=>changes.has(topic))) return;
      if (busy) again = true;
      else queueWake();
    };
    this.listeners.add(wake);
    if (initial) schedule(initial);
    else void run();
    return () => { stopped = true; this.listeners.delete(wake); clearTimeout(timer); };
  }
}

export const live = new LiveChannel();
