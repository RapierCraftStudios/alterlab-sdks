/**
 * Coverage for #42000: geocode() posts to /api/v1/geocode with the bias fields.
 */
import MockAdapter from "axios-mock-adapter";
import { AlterLab, GeocodeResponse } from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

describe("geocode (#42000)", () => {
  it("forwards query, near, city and country and returns typed candidates", async () => {
    const client = new AlterLab({
      apiKey: "sk_test_dummy",
      logger: silentLogger,
      maxRetries: 1,
    });
    const mock = new MockAdapter(
      (client as unknown as { client: unknown }).client as never,
    );
    const bodies: Record<string, unknown>[] = [];
    const reply: GeocodeResponse = {
      query: "q",
      candidates: [
        {
          name: "Indiranagar Metro",
          address: null,
          lat: 12.97,
          lng: 77.64,
          confidence: 0.9,
          source: "nominatim",
          source_url: "https://nominatim.example/1",
          corroborated_by: [],
        },
      ],
      sources_tried: ["nominatim"],
      billing: {
        charged_microcents: 1,
        refunded_microcents: 0,
        billed_microcents: 1,
      },
    };
    mock.onPost("/api/v1/geocode").reply((config: { data?: string }) => {
      bodies.push(JSON.parse(config.data ?? "{}"));
      return [200, reply];
    });
    const res = await client.geocode({
      query: "opposite metro",
      near: { lat: 12.9, lng: 77.6 },
      city: "Bangalore",
      country: "in",
    });
    expect(bodies[0]).toEqual({
      query: "opposite metro",
      near: { lat: 12.9, lng: 77.6 },
      city: "Bangalore",
      country: "in",
    });
    expect(res.candidates[0].lat).toBe(12.97);
  });
});
