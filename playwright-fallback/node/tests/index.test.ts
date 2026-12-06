import { withFallback, GotoResponse } from "../src";

const CLOUDFLARE =
  "<html><head><title>Just a moment...</title></head><body>challenge-platform</body></html>";
const DATADOME =
  "<html><body><script src='https://geo.captcha-delivery.com/c.js'></script>datadome</body></html>";
const REAL =
  "<html><body><h1>Products</h1>" +
  "<p>An ordinary page of text.</p>".repeat(10) +
  "</body></html>";

const page = (status: number, body: string): Promise<GotoResponse> =>
  Promise.resolve({ status: () => status, url: () => "https://target.test/p", text: async () => body });

function server() {
  const paths: string[] = [];
  const fetchImpl = (async (input: any) => {
    const u = new URL(String(input));
    paths.push(u.pathname);
    if (u.pathname === "/api/v1/scrape")
      return new Response(JSON.stringify({ content: { markdown: "# real page" } }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    return new Response("{}", { status: 404 });
  }) as typeof fetch;
  return { paths, fetchImpl };
}


test.each([
  [403, CLOUDFLARE],
  [200, DATADOME],
])("challenge page (%s) is fetched via AlterLab", async (status, body) => {
  const { paths, fetchImpl } = server();
  const r = await withFallback(page(status, body), {
    apiKey: "k",
    baseUrl: "https://api.test",
    fetch: fetchImpl,
  });
  expect([r.via, r.text]).toEqual(["alterlab", "# real page"]);
  expect(paths).toEqual(["/api/v1/scrape"]);
});

test("a normal page stays in the browser", async () => {
  const { paths, fetchImpl } = server();
  const r = await withFallback(page(200, REAL), { apiKey: "k", fetch: fetchImpl });
  expect([r.via, r.text]).toEqual(["browser", REAL]);
  expect(paths).toEqual([]);
});

test("a plain 404 is not a block", async () => {
  const { paths, fetchImpl } = server();
  const r = await withFallback(page(404, "<html><body>Not found</body></html>"), { fetch: fetchImpl });
  expect(r.via).toBe("browser");
  expect(paths).toEqual([]);
});

test("a null navigation is passed through", async () => {
  expect((await withFallback(Promise.resolve(null))).via).toBe("browser");
});
