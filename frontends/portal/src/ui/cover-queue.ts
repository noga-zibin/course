// Schedule the whole catalog together so offscreen rows cannot each start a batch.
export interface CoverTask {
  key: string;
  visible: boolean;
  // Opt in to a retry budget that also cancels in-flight retries offscreen.
  visibleRetryDelays?: readonly number[];
  load: (signal: AbortSignal) => Promise<'retry' | 'transport-error' | void>;
}

const defaultRetryDelays = [2500];

export class CoverQueue {
  private rows = new Map<string, () => CoverTask[]>();
  private active = new Set<string>();
  private finished = new Set<string>();
  private timer?: ReturnType<typeof setTimeout>;
  private retryTimer?: ReturnType<typeof setTimeout>;
  private retries = new Map<string, {at: number; count: number}>();
  private activeRetries = new Map<string, AbortController>();
  private controller = new AbortController();

  row(id: string, plan: () => CoverTask[]) {
    if (this.controller.signal.aborted) this.controller = new AbortController();
    this.rows.set(id, plan);
    this.schedule();
    return () => { this.rows.delete(id); this.schedule(); };
  }

  schedule = () => {
    if (!this.timer && (this.rows.size || this.activeRetries.size || this.retryTimer) && !this.controller.signal.aborted) {
      this.timer = setTimeout(() => { this.timer = undefined; this.pump(); }, 16);
    }
  };

  private pump() {
    clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
    const now = Date.now();
    let nextRetry = Infinity;
    const jobs = Array.from(this.rows.values()).flatMap(plan => plan());
    if (this.activeRetries.size) {
      const visible = new Set(jobs.filter(job => job.visible).map(job => job.key));
      for (const [key, controller] of this.activeRetries) {
        if (!visible.has(key)) controller.abort();
      }
    }
    const pending = jobs.filter(job => {
      if (this.finished.has(job.key)) return false;
      const retry = this.retries.get(job.key);
      if (!retry) return true;
      if (!job.visible) return false;
      if (retry.at <= now) return true;
      nextRetry = Math.min(nextRetry, retry.at);
      return false;
    });
    if (Number.isFinite(nextRetry)) this.retryTimer = setTimeout(this.schedule, nextRetry - now);
    const foreground = pending.some(job => job.visible);
    const limit = foreground ? 6 : 2;
    for (const job of pending) {
      if (this.active.size >= limit) break;
      if (job.visible !== foreground || this.active.has(job.key)) continue;
      this.active.add(job.key);
      const catalogSignal = this.controller.signal;
      const count = this.retries.get(job.key)?.count ?? 0;
      const retryController = count > 0 && job.visibleRetryDelays ? new AbortController() : undefined;
      if (retryController) this.activeRetries.set(job.key, retryController);
      const signal = retryController?.signal ?? catalogSignal;
      void job.load(signal).catch(() => {}).then(result => {
        if (catalogSignal.aborted) return;
        this.active.delete(job.key);
        this.activeRetries.delete(job.key);
        // A dropped connection can recover immediately. Keep the longer
        // cooldown for gateway timeouts and all subsequent attempts.
        const delays = job.visibleRetryDelays ?? defaultRetryDelays;
        const delay = result === 'transport-error' && count === 0 && delays.length ? 250 : delays[count];
        if ((result === 'retry' || result === 'transport-error' || signal.aborted) && delay !== undefined) {
          this.retries.set(job.key, {at: Date.now() + delay, count: count + 1});
        } else {
          this.retries.delete(job.key);
          this.finished.add(job.key);
        }
        this.schedule();
      });
    }
  }

  close() {
    clearTimeout(this.timer);
    clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
    this.controller.abort();
    for (const controller of this.activeRetries.values()) controller.abort();
    this.activeRetries.clear();
    this.rows.clear();
    this.active.clear();
    this.finished.clear();
    this.retries.clear();
    this.timer = undefined;
  }
}
