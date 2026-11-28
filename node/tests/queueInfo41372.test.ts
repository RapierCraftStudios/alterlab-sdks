/**
 * #41372: typed job `queue` info and the `queue_timeout` terminal.
 */
import MockAdapter from "axios-mock-adapter";
import {
  AlterLab,
  JobFailedError,
  QUEUE_TIMEOUT_CODES,
  type BatchQueueSummary,
  type JobStatusResponse,
  type QueueInfo,
} from "../src/index";

function makeClient() {
  const client = new AlterLab({
    apiKey: "sk_test_dummy",
    maxRetries: 1,
    retryDelay: 1,
  });
  const mock = new MockAdapter(
    (client as unknown as { client: unknown }).client as never,
  );
  return { client, mock };
}

describe("queue visibility (#41372)", () => {
  it("getJobStatus returns the typed queue object", async () => {
    const { client, mock } = makeClient();
    const queue: QueueInfo = {
      position: 4,
      estimated_start_at: "2026-11-23T12:00:00Z",
      source: "dispatch",
    };
    mock
      .onGet("/api/v1/jobs/j1")
      .reply(200, { job_id: "j1", status: "queued", queue });
    const status: JobStatusResponse = await client.getJobStatus("j1");
    expect(status.queue).toEqual(queue);
    expect(status.queue?.position).toBe(4);
  });

  it("long-polls getJobStatus with wait", async () => {
    const { client, mock } = makeClient();
    mock.onGet("/api/v1/jobs/j1", { params: { wait: 20 } }).reply(200, {
      job_id: "j1",
      status: "succeeded",
      queue: null,
    });
    const status = await client.getJobStatus("j1", 20);
    expect(status.status).toBe("succeeded");
    expect(status.queue).toBeNull();
  });

  it("waitForJob raises queue_timeout as a retryable JobFailedError", async () => {
    const { client, mock } = makeClient();
    mock.onGet("/api/v1/jobs/j2").reply(200, {
      job_id: "j2",
      status: "failed",
      error: {
        message: "The job did not start in time and was refunded.",
        error_code: "queue_timeout",
      },
      next_action: {
        type: "wait",
        reason_class: "queue_timeout",
        retryable: true,
        retry_after_s: 60,
        charged: false,
      },
    });
    let caught: unknown;
    try {
      await client.waitForJob("j2", { pollInterval: 1 });
    } catch (e) {
      caught = e;
    }
    expect(caught).toBeInstanceOf(JobFailedError);
    const err = caught as JobFailedError;
    expect(err.errorCode).toBe("queue_timeout");
    expect(err.code).toBe("queue_timeout");
    expect(QUEUE_TIMEOUT_CODES).toContain(err.errorCode);
    expect(err.retryable).toBe(true);
    expect(err.retryAfterSeconds).toBe(60);
    expect(err.charged).toBe(false);
  });

  it("exports the batch queue summary type", () => {
    const summary: BatchQueueSummary = {
      queued: 3,
      parked: 1,
      next_position: 2,
      latest_estimated_start_at: null,
    };
    expect(summary.queued + summary.parked).toBe(4);
    expect([...QUEUE_TIMEOUT_CODES]).toEqual([
      "queue_timeout",
      "queue_expired",
    ]);
  });
});
