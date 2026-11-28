/**
 * Coverage for #40635: Node SDK response types expose `tag` on
 * BatchSearchResponse and `cost_usd` on ExtractionUsageSummaryResponse.
 *
 * ts-jest type-checks this file, so reading a field the SDK interfaces do not
 * declare fails compilation.
 */
import MockAdapter from "axios-mock-adapter";
import {
  AlterLab,
  BatchSearchResponse,
  ExtractionUsageSummaryResponse,
} from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

function makeClient() {
  const client = new AlterLab({
    apiKey: "sk_test_dummy",
    logger: silentLogger,
    maxRetries: 1,
  });
  const mock = new MockAdapter(
    (client as unknown as { client: unknown }).client as never,
  );
  return { client, mock };
}

describe("response drift fields (#40635)", () => {
  it("types BatchSearchResponse.tag", async () => {
    const { client, mock } = makeClient();
    mock.onPost("/api/v1/search/batch").reply(202, {
      batch_id: "b1",
      total_queries: 1,
      status: "processing",
      estimated_credits: 1,
      job_ids: ["j1"],
      tag: "nightly",
    });

    const res: BatchSearchResponse = await client.batchSearch({
      queries: ["q"],
      tag: "nightly",
    });

    expect(res.tag).toBe("nightly");
  });

  it("types ExtractionUsageSummaryResponse.cost_usd", async () => {
    const { client, mock } = makeClient();
    mock.onGet("/api/v1/extract/usage/summary").reply(200, {
      total_requests: 3,
      total_cost_microcents: 1500,
      cost_usd: "0.001500",
    });

    const res: ExtractionUsageSummaryResponse =
      await client.getExtractionUsageSummary({ days: 1 });

    expect(res.cost_usd).toBe("0.001500");
  });
});
