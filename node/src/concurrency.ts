/**
 * Client-side pacing for `scrape()` (#40685).
 *
 * Calls from one client instance are queued per registrable domain (and
 * under a global cap) so `Promise.all(urls.map(u => client.scrape(...)))`
 * does not burst a whole list at one site. The limit is uniform: there is
 * no per-site table.
 */

/** Generic second-level labels used under 2-letter ccTLDs (e.g. `co.uk`). */
const GENERIC_SECOND_LEVEL = new Set([
  "co",
  "com",
  "net",
  "org",
  "gov",
  "edu",
  "ac",
  "or",
  "ne",
  "go",
]);

/**
 * Approximate registrable domain of `url`, used as the pacing key.
 *
 * `a.example.com` -> `example.com`, `shop.foo.co.uk` -> `foo.co.uk`.
 * IP literals and single-label hosts are returned as-is; an unparseable
 * URL falls back to the raw string.
 */
export function domainKey(url: string): string {
  let host: string;
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    return url;
  }
  if (!host) return url;
  if (host.startsWith("[") || /^\d{1,3}(\.\d{1,3}){3}$/.test(host)) {
    return host;
  }
  host = host.replace(/\.$/, "");
  if (host.startsWith("www.")) host = host.slice(4);
  const labels = host.split(".");
  if (labels.length <= 2) return host;
  const tld = labels[labels.length - 1];
  const sld = labels[labels.length - 2];
  const take = tld.length === 2 && GENERIC_SECOND_LEVEL.has(sld) ? 3 : 2;
  return labels.slice(-take).join(".");
}

interface Lane {
  active: number;
  pausedUntil: number;
  waiters: Array<() => void>;
  timer?: ReturnType<typeof setTimeout>;
}

/**
 * Per-domain plus global concurrency limiter. A cap of 0 disables it.
 * Waiters are FIFO within a domain; a waiter held only by the global cap
 * never blocks another domain's waiter from starting when a slot frees.
 */
export class ScrapeLimiter {
  private lanes = new Map<string, Lane>();
  private active = 0;

  constructor(
    readonly maxConcurrency: number,
    readonly maxConcurrencyPerDomain: number,
  ) {}

  private lane(key: string): Lane {
    let lane = this.lanes.get(key);
    if (!lane) {
      lane = { active: 0, pausedUntil: 0, waiters: [] };
      this.lanes.set(key, lane);
    }
    return lane;
  }

  private canStart(lane: Lane): boolean {
    if (this.maxConcurrency > 0 && this.active >= this.maxConcurrency) {
      return false;
    }
    if (
      this.maxConcurrencyPerDomain > 0 &&
      lane.active >= this.maxConcurrencyPerDomain
    ) {
      return false;
    }
    return Date.now() >= lane.pausedUntil;
  }

  private start(lane: Lane): void {
    lane.active += 1;
    this.active += 1;
  }

  /** Start every waiter that is now eligible, across all lanes. */
  private drain(): void {
    for (const [key, lane] of this.lanes) {
      while (lane.waiters.length > 0 && this.canStart(lane)) {
        this.start(lane);
        lane.waiters.shift()!();
      }
      this.gc(key, lane);
    }
  }

  private gc(key: string, lane: Lane): void {
    if (
      lane.active === 0 &&
      lane.waiters.length === 0 &&
      lane.timer === undefined &&
      Date.now() >= lane.pausedUntil
    ) {
      this.lanes.delete(key);
    }
  }

  private async acquire(key: string): Promise<void> {
    const lane = this.lane(key);
    if (lane.waiters.length === 0 && this.canStart(lane)) {
      this.start(lane);
      return;
    }
    await new Promise<void>((resolve) => lane.waiters.push(resolve));
  }

  private release(key: string): void {
    const lane = this.lanes.get(key);
    if (lane) lane.active -= 1;
    this.active -= 1;
    this.drain();
  }

  /** Run `fn` once a slot for `key` is free; the slot is released after it settles. */
  async run<T>(key: string, fn: () => Promise<T>): Promise<T> {
    if (this.maxConcurrency <= 0 && this.maxConcurrencyPerDomain <= 0) {
      const lane = this.lanes.get(key);
      const wait = lane ? lane.pausedUntil - Date.now() : 0;
      if (wait > 0) await new Promise((r) => setTimeout(r, wait));
      return fn();
    }
    await this.acquire(key);
    try {
      return await fn();
    } finally {
      this.release(key);
    }
  }

  /** Hold new starts for `key` for `ms` (a 429 Retry-After or back-off window). */
  pause(key: string, ms: number): void {
    if (!(ms > 0)) return;
    const lane = this.lane(key);
    const until = Date.now() + ms;
    if (until <= lane.pausedUntil) return;
    lane.pausedUntil = until;
    if (lane.timer !== undefined) clearTimeout(lane.timer);
    lane.timer = setTimeout(() => {
      lane.timer = undefined;
      this.drain();
    }, ms);
    // Not unref'd: queued scrapes may be the only pending work, and the
    // process must stay alive until the pause ends and they start.
  }
}

/** Options for `AlterLab.scrapeMany`. */
export interface ScrapeManyOptions {
  /** At or below this many items, scrape through the limiter; above, use `/batch` (default 20). */
  batchThreshold?: number;
  /** Batch poll interval in ms (default 2000). */
  pollIntervalMs?: number;
  /** Give up waiting on a batch after this many ms (default 600000). */
  timeoutMs?: number;
  /** Sent as `queue_over_limit` on each batch (default true). */
  queueOverLimit?: boolean;
}

type Obj = Record<string, unknown>;

/** Client calls `runScrapeMany` needs; kept loose so this module stays type-independent. */
export interface ScrapeManyDeps {
  scrape(request: Obj): Promise<unknown>;
  batchScrape(request: Obj): Promise<{
    batch_id: string;
    jobs?: Array<{
      index: number;
      status?: string;
      job_id?: string | null;
      rejected?: { reason?: string } | null;
    }> | null;
    rejected_items?: Array<{ index: number; reason?: string }> | null;
  }>;
  getBatchStatus(
    batchId: string,
    options: { include: "results"; offset?: number },
  ): Promise<{
    pending: number;
    paused_reason?: Obj | null;
    items?: Array<{
      job_id: string;
      status: string;
      result?: Obj | null;
      error?: string | null;
    }> | null;
    next_offset?: number | null;
  }>;
  getJobStatus(jobId: string): Promise<{ result?: unknown }>;
  sleep(ms: number): Promise<void>;
}

const BATCH_MAX = 100;
const DONE = new Set(["completed", "succeeded", "success"]);
const FAILED = new Set(["failed", "error", "cancelled", "canceled", "expired"]);

function toError(reason: unknown): Error {
  return reason instanceof Error ? reason : new Error(String(reason));
}

/** Index-aligned scrape of `items`; see `AlterLab.scrapeMany`. */
export async function runScrapeMany(
  deps: ScrapeManyDeps,
  items: Array<string | Obj>,
  options: ScrapeManyOptions = {},
): Promise<unknown[]> {
  const requests: Obj[] = items.map((item) =>
    typeof item === "string" ? { url: item } : item,
  );
  const threshold = options.batchThreshold ?? 20;
  if (requests.length <= threshold) {
    const settled = await Promise.allSettled(
      requests.map((r) => deps.scrape(r)),
    );
    return settled.map((s) =>
      s.status === "fulfilled" ? s.value : toError(s.reason),
    );
  }

  const results: unknown[] = new Array(requests.length).fill(undefined);
  const pollMs = options.pollIntervalMs ?? 2000;
  const timeoutMs = options.timeoutMs ?? 600000;
  for (let start = 0; start < requests.length; start += BATCH_MAX) {
    const chunk = requests.slice(start, start + BATCH_MAX);
    const batch = await deps.batchScrape({
      urls: chunk,
      queue_over_limit: options.queueOverLimit ?? true,
    });
    const slotByJob = new Map<string, number>();
    for (const job of batch.jobs ?? []) {
      const slot = start + job.index;
      if (!job.job_id || job.status === "rejected") {
        results[slot] = new Error(
          `rejected by batch: ${job.rejected?.reason ?? "rejected"}`,
        );
      } else {
        slotByJob.set(job.job_id, slot);
      }
    }
    for (const item of batch.rejected_items ?? []) {
      const slot = start + item.index;
      if (results[slot] === undefined) {
        results[slot] = new Error(
          `rejected by batch: ${item.reason ?? "rejected"}`,
        );
      }
    }

    const deadline = Date.now() + timeoutMs;
    const seen = new Set<string>();
    for (;;) {
      let offset: number | undefined;
      let pending = 0;
      let pausedReason: Obj | null | undefined;
      const paused: number[] = [];
      do {
        const status = await deps.getBatchStatus(batch.batch_id, {
          include: "results",
          ...(offset !== undefined ? { offset } : {}),
        });
        pending = status.pending;
        pausedReason = status.paused_reason;
        for (const item of status.items ?? []) {
          const slot = slotByJob.get(item.job_id);
          if (slot === undefined || seen.has(item.job_id)) continue;
          const st = item.status.toLowerCase();
          if (DONE.has(st)) {
            seen.add(item.job_id);
            results[slot] =
              item.result != null
                ? item.result
                : ((await deps.getJobStatus(item.job_id)).result ?? null);
          } else if (FAILED.has(st) || item.error) {
            seen.add(item.job_id);
            results[slot] = new Error(item.error ?? `job ${st}`);
          } else if (st === "paused") {
            paused.push(slot);
          }
        }
        offset = status.next_offset ?? undefined;
      } while (offset !== undefined);

      if (pending === 0) {
        for (const slot of paused) {
          results[slot] = new Error(
            `paused by batch ${batch.batch_id}: ${JSON.stringify(pausedReason ?? "paused")}`,
          );
        }
        break;
      }
      if (Date.now() >= deadline) {
        throw new Error(
          `Batch ${batch.batch_id} did not finish within ${timeoutMs}ms`,
        );
      }
      await deps.sleep(pollMs);
    }
    for (const slot of slotByJob.values()) {
      if (results[slot] === undefined) {
        results[slot] = new Error(`no result for batch ${batch.batch_id}`);
      }
    }
  }
  return results;
}
