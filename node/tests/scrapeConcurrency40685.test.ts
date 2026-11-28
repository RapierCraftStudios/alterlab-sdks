/**
 * #40685: per-domain client-side pacing for scrape(), lane pause on 429
 * Retry-After, and scrapeMany (limiter path and /batch routing).
 */
import MockAdapter from "axios-mock-adapter";
import { AlterLab, AlterLabOptions } from "../src/index";
import { domainKey } from "../src/concurrency";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

function setup(options: Partial<AlterLabOptions> = {}, latencyMs = 50) {
  const client = new AlterLab({
    apiKey: "sk_test_dummy",
    logger: silentLogger,
    retryDelay: 1,
    ...options,
  });
  const mock = new MockAdapter(
    (client as unknown as { client: unknown }).client as never,
  );
  const inFlight = new Map<string, number>();
  const peak = new Map<string, number>();
  let total = 0;
  let peakTotal = 0;
  const starts: Array<{ url: string; at: number }> = [];
  const scrapeUrls: string[] = [];
  mock.onPost("/api/v1/scrape").reply(async (config) => {
    const url = JSON.parse(config.data).url as string;
    scrapeUrls.push(url);
    const host = new URL(url).hostname;
    starts.push({ url, at: Date.now() });
    inFlight.set(host, (inFlight.get(host) ?? 0) + 1);
    peak.set(host, Math.max(peak.get(host) ?? 0, inFlight.get(host)!));
    total += 1;
    peakTotal = Math.max(peakTotal, total);
    await delay(latencyMs);
    inFlight.set(host, inFlight.get(host)! - 1);
    total -= 1;
    if (url.includes("fail")) return [400, { detail: "bad url" }];
    return [200, { url, content: "ok" }];
  });
  return {
    client,
    mock,
    peak,
    starts,
    scrapeUrls,
    peakTotal: () => peakTotal,
  };
}

describe("per-domain limiter (#40685)", () => {
  it("queues a 20-way Promise.all against one domain to 3 in flight", async () => {
    const { client, peak } = setup();
    const urls = Array.from(
      { length: 20 },
      (_, i) => `https://shop.example.com/p${i}`,
    );
    const results = await Promise.all(
      urls.map((url) => client.scrape({ url })),
    );
    expect(results).toHaveLength(20);
    expect(peak.get("shop.example.com")).toBe(3);
  });

  it("keeps parallelism across different domains", async () => {
    const { client, peak, peakTotal } = setup();
    const urls = Array.from(
      { length: 20 },
      (_, i) => `https://d${i % 4}.test/p${i}`,
    );
    await Promise.all(urls.map((url) => client.scrape({ url })));
    expect(peakTotal()).toBeGreaterThan(3);
    for (let d = 0; d < 4; d++)
      expect(peak.get(`d${d}.test`)).toBeLessThanOrEqual(3);
  });

  it("maxConcurrencyPerDomain: 0 disables the per-domain cap", async () => {
    const { client, peak } = setup({ maxConcurrencyPerDomain: 0 });
    const urls = Array.from({ length: 20 }, (_, i) => `https://one.test/p${i}`);
    await Promise.all(urls.map((url) => client.scrape({ url })));
    expect(peak.get("one.test")).toBe(20);
  });

  it("maxConcurrency caps the client overall", async () => {
    const { client, peakTotal } = setup({ maxConcurrency: 4 });
    const urls = Array.from({ length: 12 }, (_, i) => `https://h${i}.test/`);
    await Promise.all(urls.map((url) => client.scrape({ url })));
    expect(peakTotal()).toBe(4);
  });

  it("rejects invalid caps", () => {
    expect(
      () => new AlterLab({ apiKey: "k", maxConcurrencyPerDomain: -1 }),
    ).toThrow(/maxConcurrencyPerDomain/);
    expect(() => new AlterLab({ apiKey: "k", maxConcurrency: 1.5 })).toThrow(
      /maxConcurrency/,
    );
  });

  it("keys lanes by registrable domain with no per-site table", () => {
    expect(domainKey("https://a.example.com/x")).toBe("example.com");
    expect(domainKey("https://b.example.com/y")).toBe("example.com");
    expect(domainKey("https://www.example.com/")).toBe("example.com");
    expect(domainKey("https://x.co.uk/")).toBe("x.co.uk");
    expect(domainKey("https://shop.y.co.uk/")).toBe("y.co.uk");
    expect(domainKey("http://127.0.0.1:8080/")).toBe("127.0.0.1");
    expect(domainKey("not a url")).toBe("not a url");
  });

  it("subdomains share one lane", async () => {
    const { client, peak } = setup({ maxConcurrencyPerDomain: 1 });
    await Promise.all([
      client.scrape({ url: "https://a.example.com/" }),
      client.scrape({ url: "https://b.example.com/" }),
    ]);
    expect(peak.get("a.example.com")).toBe(1);
    expect(peak.get("b.example.com")).toBe(1);
  });

  it("pauses that domain's lane on a 429 Retry-After", async () => {
    const client = new AlterLab({
      apiKey: "sk_test_dummy",
      logger: silentLogger,
      maxRetries: 1,
      maxConcurrencyPerDomain: 1,
    });
    const mock = new MockAdapter(
      (client as unknown as { client: unknown }).client as never,
    );
    const starts: Record<string, number> = {};
    let first = true;
    mock.onPost("/api/v1/scrape").reply(async (config) => {
      const url = JSON.parse(config.data).url as string;
      starts[url] = Date.now();
      if (first && url.includes("slow.test")) {
        first = false;
        return [429, { detail: "rate limited" }, { "retry-after": "1" }];
      }
      return [200, { url }];
    });
    const t0 = Date.now();
    const settled = await Promise.allSettled([
      client.scrape({ url: "https://slow.test/1" }),
      client.scrape({ url: "https://slow.test/2" }),
      client.scrape({ url: "https://other.test/1" }),
    ]);
    expect(settled[0].status).toBe("rejected");
    expect(settled[1].status).toBe("fulfilled");
    expect(starts["https://slow.test/2"] - t0).toBeGreaterThanOrEqual(900);
    expect(starts["https://other.test/1"] - t0).toBeLessThan(500);
  });

  it("throughput: 100 URLs over 50 domains within 1.2x the uncapped wall time", async () => {
    const urls = Array.from(
      { length: 100 },
      (_, i) => `https://site${i % 50}.test/p${i}`,
    );
    const run = async (opts: Partial<AlterLabOptions>) => {
      const { client } = setup(opts, 200);
      const t0 = Date.now();
      await Promise.all(urls.map((url) => client.scrape({ url })));
      return Date.now() - t0;
    };
    const baseline = await run({
      maxConcurrency: 0,
      maxConcurrencyPerDomain: 0,
    });
    const limited = await run({});
    expect(limited).toBeLessThanOrEqual(baseline * 1.2);
  });
});

describe("scrapeMany (#40685)", () => {
  it("returns index-aligned results with partial failure", async () => {
    const { client, scrapeUrls } = setup({}, 5);
    const items = [
      "https://a.test/0",
      { url: "https://a.test/1" },
      "https://a.test/fail",
      "https://b.test/3",
      "https://b.test/4",
    ];
    const results = await client.scrapeMany(items);
    expect(results).toHaveLength(5);
    expect((results[0] as { url: string }).url).toBe("https://a.test/0");
    expect((results[1] as { url: string }).url).toBe("https://a.test/1");
    expect(results[2]).toBeInstanceOf(Error);
    expect((results[4] as { url: string }).url).toBe("https://b.test/4");
    expect(scrapeUrls).toHaveLength(5);
  });

  it("routes more than 20 URLs to /batch with queue_over_limit", async () => {
    const { client, mock, scrapeUrls } = setup();
    (client as unknown as { sleep: (ms: number) => Promise<void> }).sleep =
      async () => undefined;
    const urls = Array.from({ length: 21 }, (_, i) => `https://x.test/${i}`);
    let payload: {
      urls: Array<{ url: string }>;
      queue_over_limit: boolean;
    } | null = null;
    mock.onPost("/api/v1/batch").reply((config) => {
      payload = JSON.parse(config.data);
      return [
        200,
        {
          batch_id: "b1",
          jobs: urls.map((url, index) =>
            index === 7
              ? {
                  index,
                  url,
                  status: "rejected",
                  rejected: { reason: "over_limit" },
                }
              : { index, url, status: "queued", job_id: `j${index}` },
          ),
        },
      ];
    });
    let polls = 0;
    mock.onGet("/api/v1/batch/b1").reply((config) => {
      expect(config.params.include).toBe("results");
      polls += 1;
      if (polls === 1) return [200, { pending: 20, items: [] }];
      // Items come back out of order; mapping must use job_id -> index.
      const items = urls
        .map((url, index) => ({ url, index }))
        .filter(({ index }) => index !== 7)
        .reverse()
        .map(({ url, index }) =>
          index === 3
            ? { job_id: `j${index}`, url, status: "failed", error: "blocked" }
            : {
                job_id: `j${index}`,
                url,
                status: "completed",
                result: { url },
              },
        );
      return [200, { pending: 0, items }];
    });
    const results = await client.scrapeMany(urls);
    expect(scrapeUrls).toHaveLength(0);
    expect(payload!.queue_over_limit).toBe(true);
    expect(payload!.urls).toHaveLength(21);
    expect(results).toHaveLength(21);
    results.forEach((r, i) => {
      if (i === 3 || i === 7) {
        expect(r).toBeInstanceOf(Error);
      } else {
        expect((r as { url: string }).url).toBe(urls[i]);
      }
    });
    expect((results[7] as Error).message).toMatch(/over_limit/);
    expect((results[3] as Error).message).toMatch(/blocked/);
  });
});
