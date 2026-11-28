/** Coverage for #41402: `estimateCost` accepts and forwards `suggestions`. */
import MockAdapter from "axios-mock-adapter";
import { AlterLab, CostEstimateRequest } from "../src/index";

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

describe("estimateCost suggestions (#41402)", () => {
  it("forwards suggestions=false to the estimate endpoint", async () => {
    const { client, mock } = makeClient();
    let body: Record<string, unknown> = {};
    mock.onPost("/api/v1/scrape/estimate").reply((config) => {
      body = JSON.parse(config.data);
      return [200, {}];
    });
    const request: CostEstimateRequest = {
      url: "https://e.com/1",
      suggestions: false,
    };
    await client.estimateCost(request);
    expect(body.suggestions).toBe(false);
  });
});
