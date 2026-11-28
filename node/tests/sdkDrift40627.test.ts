/**
 * Coverage for #40627: org header on tag-approval and spend-limit methods,
 * typed Hands request bodies.
 */
import MockAdapter from "axios-mock-adapter";
import { AlterLab } from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

interface Seen {
  method?: string;
  url?: string;
  data: unknown;
  headers: Record<string, unknown>;
}

function setup() {
  const client = new AlterLab({
    apiKey: "sk_test_dummy",
    logger: silentLogger,
    maxRetries: 1,
  });
  const mock = new MockAdapter(
    (client as unknown as { client: unknown }).client as never,
  );
  const seen: Seen[] = [];
  mock.onAny().reply((config) => {
    seen.push({
      method: config.method,
      url: config.url,
      data: config.data ? JSON.parse(config.data) : undefined,
      headers: config.headers as Record<string, unknown>,
    });
    return [200, {}];
  });
  return { client, seen };
}

type Call = (c: AlterLab, org?: string) => Promise<unknown>;
const org = (o?: string) => (o === undefined ? {} : { organizationId: o });

const CASES: [string, string, string, Call, unknown][] = [
  [
    "getTagApproval",
    "get",
    "/api/v1/usage-tags/t/approval",
    (c, o) => c.getTagApproval("t", org(o)),
    undefined,
  ],
  [
    "setTagApproval",
    "put",
    "/api/v1/usage-tags/t/approval",
    (c, o) => c.setTagApproval("t", 5, org(o)),
    { approval_above_usd: 5 },
  ],
  [
    "setKeyLimits",
    "put",
    "/api/v1/api-keys/k/limits",
    (c, o) => c.setKeyLimits("k", { enabled: true }, org(o)),
    { enabled: true },
  ],
  [
    "setAccountLimits",
    "put",
    "/api/v1/account/limits",
    (c, o) => c.setAccountLimits({ enabled: true }, org(o)),
    { enabled: true },
  ],
  [
    "setGrantLimits",
    "put",
    "/api/v1/oauth-grants/g/limits",
    (c, o) => c.setGrantLimits("g", { enabled: true }, org(o)),
    { enabled: true },
  ],
];

describe("organizationId header (#40627)", () => {
  it.each(CASES)("%s", async (_n, method, url, call, body) => {
    const a = setup();
    await call(a.client, "org_1");
    expect(a.seen[0].headers["X-Organization-Id"]).toBe("org_1");
    expect(a.seen[0].method).toBe(method);
    expect(a.seen[0].url).toBe(url);
    expect(a.seen[0].data).toEqual(body);

    const b = setup();
    await call(b.client);
    expect(b.seen[0].headers["X-Organization-Id"]).toBeUndefined();
    expect(b.seen[0].url).toBe(url);
    expect(b.seen[0].data).toEqual(body);
  });
});

describe("typed Hands requests (#40627)", () => {
  it("posts bodies verbatim", async () => {
    const { client, seen } = setup();
    const act = {
      actions: [
        { type: "click", selector: "#a" },
        { type: "navigate", url: "x" },
      ],
      budget_kind: "post" as const,
      provenance: { source: "plan" as const },
      bindings: [{ index: 0, field: "text" as const, user_authored: true }],
      require_verified: true,
    };
    const vision = { x: 1, y: 2, expect: { changed: true } };
    const growth = { rules: { a: "b" }, accounts: [{ h: "x" }] };
    await client.handsAct("t1", act);
    await client.handsVisionAct("t1", vision);
    await client.createGrowthRun(growth);
    expect(seen.map((s) => [s.url, s.data])).toEqual([
      ["/api/v1/hands/tasks/t1/act", act],
      ["/api/v1/hands/tasks/t1/vision/act", vision],
      ["/api/v1/hands/growth-run", growth],
    ]);
  });

  it("rejects incomplete bodies at compile time", () => {
    const { client } = setup();
    const never = (p: Promise<unknown>) => p.catch(() => undefined);
    // @ts-expect-error x and y are required
    void never(client.handsVisionAct("t", { selector: "a" }));
    // @ts-expect-error actions is required
    void never(client.handsAct("t", { recipe: "r" }));
  });
});
