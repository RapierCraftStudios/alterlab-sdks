import {
  alterlabFallbackTool,
  fetchWithAlterLabFallback,
  isBlocked,
} from "../src";

const GOOD =
  "<html><body><h1>Article</h1>" +
  "<p>Real content sentence.</p>".repeat(10) +
  "</body></html>";
const CHALLENGE =
  "<html><head><title>Just a moment...</title></head><body>Checking your browser</body></html>";
const SHELL =
  '<html><body><div id="root"></div><script src="/a.js"></script></body></html>';

function alterlab() {
  const calls: string[] = [];
  const alterlabFetch = (async (_url: string, init?: RequestInit) => {
    calls.push(String(init?.body));
    return new Response(
      JSON.stringify({ content: { markdown: "# via alterlab" } }),
      { status: 200 },
    );
  }) as unknown as typeof fetch;
  return { calls, alterlabFetch };
}

describe("fetchWithAlterLabFallback", () => {
  it.each([
    [403, "Forbidden"],
    [429, "slow down"],
    [200, CHALLENGE],
    [200, SHELL],
    [200, ""],
  ])("retries via AlterLab on a block signal (%s)", async (status, text) => {
    const { calls, alterlabFetch } = alterlab();
    const out = await fetchWithAlterLabFallback("https://e.com/p", {
      fetch: async () => ({ status, text }),
      apiKey: "k",
      alterlabFetch,
    });
    expect(out).toEqual({ content: "# via alterlab", via: "alterlab" });
    expect(calls).toHaveLength(1);
  });

  it.each([
    [200, GOOD],
    [404, "Not found"],
    [500, "boom"],
  ])(
    "never calls AlterLab for a non-block result (%s)",
    async (status, text) => {
      const { calls, alterlabFetch } = alterlab();
      const out = await fetchWithAlterLabFallback("https://e.com/p", {
        fetch: async () => ({ status, text }),
        apiKey: "k",
        alterlabFetch,
      });
      expect(out).toEqual({ content: text, via: "fetch" });
      expect(calls).toHaveLength(0);
    },
  );

  it("does not treat a network error as a block signal", async () => {
    const { calls, alterlabFetch } = alterlab();
    await expect(
      fetchWithAlterLabFallback("https://e.com/p", {
        fetch: async () => {
          throw new Error("ECONNRESET");
        },
        apiKey: "k",
        alterlabFetch,
      }),
    ).rejects.toThrow("ECONNRESET");
    expect(calls).toHaveLength(0);
  });

  it("accepts a Response from the caller's fetch", async () => {
    const { alterlabFetch } = alterlab();
    const out = await fetchWithAlterLabFallback("https://e.com/p", {
      fetch: async () => new Response("denied", { status: 403 }),
      apiKey: "k",
      alterlabFetch,
    });
    expect(out.via).toBe("alterlab");
  });
});

describe("alterlabFallbackTool", () => {
  it("exposes a trigger-first description and executes the fallback flow", async () => {
    const t = alterlabFallbackTool({
      fetch: async () => ({ status: 200, text: GOOD }),
    });
    expect(t.description).toContain("403/429");
    const out = await t.execute!(
      { url: "https://e.com/p" },
      { toolCallId: "1", messages: [] },
    );
    expect(out).toBe(GOOD);
  });

  it("isBlocked leaves plain text alone", () => {
    expect(isBlocked(200, "Plain text body that is a normal document.")).toBe(
      false,
    );
  });
});

describe("AlterLab call identity and errors", () => {
  const blocked = async () => ({ status: 403, text: "Forbidden" });

  it("sends ai-sdk/<package version> as X-AlterLab-Source", async () => {
    let headers: Record<string, string> = {};
    await fetchWithAlterLabFallback("https://e.com/p", {
      fetch: blocked,
      apiKey: "k",
      alterlabFetch: (async (_u: string, init?: RequestInit) => {
        headers = init?.headers as Record<string, string>;
        return new Response(JSON.stringify({ content: "x" }), { status: 200 });
      }) as unknown as typeof fetch,
    });
    const { version } = require("../package.json");
    expect(headers["X-AlterLab-Source"]).toBe(`ai-sdk/${version}`);
  });

  it("links tagged billing when out of credit", async () => {
    await expect(
      fetchWithAlterLabFallback("https://e.com/p", {
        fetch: blocked,
        apiKey: "k",
        alterlabFetch: (async () =>
          new Response("{}", { status: 402 })) as unknown as typeof fetch,
      }),
    ).rejects.toThrow(
      "dashboard/billing?utm_source=ai-sdk&utm_medium=sdk&utm_campaign=insufficient-funds",
    );
  });
});
