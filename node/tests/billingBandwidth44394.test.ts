/**
 * #44394: BillingDetails types the `bandwidth` and `requests` sub-objects. ts-jest
 * type-checks this file, so reading an undeclared field fails compilation.
 */
import MockAdapter from "axios-mock-adapter";
import { AlterLab, ScrapeResponse } from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

describe("billing bandwidth fields (#44394)", () => {
  it("exposes bandwidth and requests on billing", async () => {
    const client = new AlterLab({
      apiKey: "sk_test_dummy",
      logger: silentLogger,
      maxRetries: 1,
    });
    const mock = new MockAdapter(
      (client as unknown as { client: unknown }).client as never,
    );
    mock.onPost(/scrape/).reply(200, {
      url: "https://example.com",
      status_code: 200,
      content: "x",
      headers: {},
      billing: {
        byop_applied: false,
        byos_applied: false,
        bandwidth: {
          proxy_bytes: 5000000,
          unit_bytes: 2097152,
          units: 3,
          extra_units: 2,
          extra_credits: 400,
          extra_credits_usd: "0.000400",
          pool: "residential",
        },
        requests: {
          counted: 2,
          extra: 1,
          reason: "large_response",
          proxy_bytes: 5000000,
          byte_allowance_bytes: 3145728,
        },
      },
    });
    const res: ScrapeResponse = await client.scrape({
      url: "https://example.com",
    });
    const bw = res.billing?.bandwidth;
    expect(bw?.proxy_bytes).toBe(5000000);
    expect(bw?.unit_bytes).toBe(2097152);
    expect(bw?.units).toBe(3);
    expect(bw?.extra_units).toBe(2);
    expect(bw?.extra_credits).toBe(400);
    expect(bw?.pool).toBe("residential");
    expect(res.billing?.requests?.counted).toBe(2);
  });
});
