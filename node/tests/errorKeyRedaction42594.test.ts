/**
 * #42594: no thrown SDK error may expose the API key through util.inspect,
 * JSON.stringify, String(e), its config/request or its cause.
 */
import util from "util";
import axios from "axios";
import MockAdapter from "axios-mock-adapter";
import {
  AlterLab,
  AlterLabError,
  InsufficientFundsError,
  RateLimitError,
} from "../src/index";

const KEY = "sk_test_SENTINEL_42594_abcdef";

async function thrown(
  reply: (mock: MockAdapter) => void,
  call: (c: AlterLab) => Promise<unknown> = (c) =>
    c.scrape({ url: "https://example.com" }),
): Promise<any> {
  const mock = new MockAdapter(axios);
  reply(mock);
  const client = new AlterLab({ apiKey: KEY, maxRetries: 1 });
  try {
    await call(client);
  } catch (e) {
    return e;
  } finally {
    mock.restore();
  }
  throw new Error("expected throw");
}

function expectNoKey(e: any): void {
  expect(util.inspect(e, { depth: 10, showHidden: true })).not.toContain(KEY);
  expect(JSON.stringify(e)).not.toContain(KEY);
  expect(String(e)).not.toContain(KEY);
  expect(util.inspect(e.cause, { depth: 10 })).not.toContain(KEY);
  expect(JSON.stringify(e.config ?? {})).not.toContain(KEY);
  expect(e.request).toBeUndefined();
  expect(JSON.stringify(e.response?.config ?? {})).not.toContain(KEY);
}

describe("error credential redaction (#42594)", () => {
  const cases: Array<[string, number, unknown]> = [
    [
      "400 bad_request",
      400,
      { detail: { code: "bad_request", message: "bad" } },
    ],
    ["401 unauthorized", 401, { detail: "no" }],
    [
      "402 insufficient funds",
      402,
      { detail: { error: "insufficient_credits" } },
    ],
    ["404 not_found", 404, { detail: "nf" }],
    ["422 validation", 422, { detail: [{ msg: "blocked pattern" }] }],
    [
      "429 rate limit",
      429,
      { error: "rate_limit_exceeded", detail: { retry_after_seconds: 0 } },
    ],
    ["500 server", 500, { detail: "boom" }],
    ["503 unavailable", 503, { detail: "down" }],
  ];

  it.each(cases)("%s", async (_n, status, body) => {
    const e = await thrown((m) => m.onAny().reply(status, body));
    expect(e).toBeInstanceOf(axios.AxiosError);
    expect(e.response?.status).toBe(status);
    expectNoKey(e);
    // sanity: safe fields survive
    expect(JSON.parse(JSON.stringify(e)).status).toBe(status);
  });

  it("network error", async () => {
    const e = await thrown((m) => m.onAny().networkError());
    expect(e).toBeInstanceOf(AlterLabError);
    expectNoKey(e);
  });

  it("402/429 legacy classes", async () => {
    const funds = await thrown((m) =>
      m.onAny().reply(402, { detail: { error: "insufficient_credits" } }),
    );
    expect(funds).toBeInstanceOf(InsufficientFundsError);
    expectNoKey(funds);
    const rl = await thrown((m) =>
      m.onAny().reply(429, { error: "rate_limit_exceeded" }),
    );
    expect(rl).toBeInstanceOf(RateLimitError);
    expectNoKey(rl);
  });

  it("422 message carries the API detail", async () => {
    const e = await thrown((m) =>
      m.onAny().reply(422, { detail: [{ msg: "blocked pattern" }] }),
    );
    expect(e.message).toContain("blocked pattern");
  });
});
