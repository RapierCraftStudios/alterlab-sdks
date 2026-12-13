import * as fs from "fs";
import * as path from "path";

// eslint-disable-next-line @typescript-eslint/no-var-requires
const seq = require("../failsafe-sequencer.js");

describe("failsafe test ordering", () => {
  it("puts listed files first in list order and keeps the rest in incoming order", () => {
    const tests = ["/r/sdk/node/tests/z.test.ts", "/r/sdk/node/tests/b.test.ts", "/r/sdk/node/tests/a.test.ts", "/r/sdk/node/tests/c.test.ts"];
    const out = seq.orderByFailsafeList(
      tests,
      ["sdk/node/tests/a.test.ts", "sdk/node/tests/b.test.ts"],
      (t: string) => t,
    );
    expect(out).toEqual([
      "/r/sdk/node/tests/a.test.ts",
      "/r/sdk/node/tests/b.test.ts",
      "/r/sdk/node/tests/z.test.ts",
      "/r/sdk/node/tests/c.test.ts",
    ]);
  });

  it("checked-in list only names files that exist", () => {
    const root = path.resolve(path.dirname(seq.ORDER_FILE), "../..");
    const listed: string[] = seq.loadFailsafeOrder();
    expect(listed.length).toBeGreaterThan(0);
    expect(listed.filter((p) => !fs.existsSync(path.join(root, p)))).toEqual([]);
  });
});
