/**
 * #45238: CrawlCancelResponse types `requests_counted`. ts-jest type-checks this
 * file, so reading an undeclared field fails compilation.
 */
import MockAdapter from "axios-mock-adapter";
import { AlterLab, CrawlCancelResponse } from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

const base = {
  crawl_id: "c1",
  status: "cancelled",
  cancelled_jobs: 2,
  credits_refunded: 10,
  credits_used: 5,
  refund_pending: false,
  message: "ok",
};

async function cancel(
  body: Record<string, unknown>,
): Promise<CrawlCancelResponse> {
  const client = new AlterLab({
    apiKey: "sk_test_dummy",
    logger: silentLogger,
    maxRetries: 1,
  });
  const mock = new MockAdapter(
    (client as unknown as { client: unknown }).client as never,
  );
  mock.onDelete(/crawl\/c1/).reply(200, body);
  return client.cancelCrawl("c1");
}

describe("cancelCrawl requests_counted (#45238)", () => {
  it("accepts requests_counted", async () => {
    const res = await cancel({ ...base, requests_counted: 7 });
    const n: number | undefined = res.requests_counted;
    expect(n).toBe(7);
  });

  it("allows requests_counted to be absent", async () => {
    const res = await cancel(base);
    expect(res.requests_counted).toBeUndefined();
    expect(res.credits_used).toBe(5);
  });
});
