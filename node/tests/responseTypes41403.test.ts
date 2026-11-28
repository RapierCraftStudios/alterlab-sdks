/**
 * Coverage for #41403: `BatchResponse` and `CrawlStatusResponse` extend the
 * generated transport types, so API fields (`completion`, `deferred_by_domain`,
 * `suggestions`) are typed, while the SDK-only members stay.
 * Type errors fail this file under ts-jest; the runtime asserts pin the shape.
 */
import type { BatchResponse, CrawlStatusResponse } from "../src/index";

type Has<T, K extends PropertyKey> = K extends keyof T ? true : false;
type IsOptional<T, K extends keyof T> = undefined extends T[K] ? true : false;

// API fields previously missing from the hand-written copies.
const hasCompletion: Has<BatchResponse, "completion"> = true;
const hasDeferred: Has<BatchResponse, "deferred_by_domain"> = true;
const hasSuggestions: Has<CrawlStatusResponse, "suggestions"> = true;
// SDK-specific members kept: deprecated total_requests, required jobs.
const hasTotalRequests: Has<BatchResponse, "total_requests"> = true;
const jobsRequired: IsOptional<BatchResponse, "jobs"> = false;
const rejectedRequired: IsOptional<BatchResponse, "rejected_items"> = false;

describe("#41403 response types follow the generated transport layer", () => {
  it("types the new batch and crawl fields", () => {
    expect([hasCompletion, hasDeferred, hasSuggestions]).toEqual([
      true,
      true,
      true,
    ]);
    expect([hasTotalRequests, jobsRequired, rejectedRequired]).toEqual([
      true,
      false,
      false,
    ]);

    const batch: BatchResponse = {
      batch_id: "b_1",
      total_urls: 1,
      total_requests: 1,
      estimated_credits: 100,
      job_ids: ["j_1"],
      jobs: [
        {
          index: 0,
          url: "https://example.com",
          status: "accepted",
          job_id: "j_1",
          rejected: null,
        },
      ],
      status: "queued",
      accepted_urls: 1,
      rejected_urls: 0,
      rejected_items: [],
      byos_applied: false,
      cost_usd: "0.000100",
      deferred_by_domain: { "example.com": { slots: 2, parked: 3 } },
      completion: null,
    };
    expect(batch.deferred_by_domain?.["example.com"]?.parked).toBe(3);

    const crawl: Pick<
      CrawlStatusResponse,
      "crawl_id" | "status" | "suggestions"
    > = {
      crawl_id: "c_1",
      status: "completed",
      suggestions: [{ type: "schedule" }],
    };
    expect(crawl.suggestions).toHaveLength(1);
  });
});
