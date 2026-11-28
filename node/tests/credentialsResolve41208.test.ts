/**
 * Coverage for #41208: the client resolves its key from an explicit option,
 * ALTERLAB_API_KEY, then $XDG_CONFIG_HOME/alterlab/credentials.json.
 */
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { AlterLab } from "../src/index";

const silentLogger = {
  debug: () => undefined,
  info: () => undefined,
  warn: () => undefined,
  error: () => undefined,
};

const saved = { ...process.env };
let dir: string;

function writeCreds(text: string) {
  mkdirSync(join(dir, "alterlab"), { recursive: true });
  writeFileSync(join(dir, "alterlab", "credentials.json"), text);
}

function keyOf(client: AlterLab): string {
  return (client as unknown as { apiKey: string }).apiKey;
}

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "alterlab-41208-"));
  process.env.XDG_CONFIG_HOME = dir;
  delete process.env.ALTERLAB_API_KEY;
});

afterEach(() => {
  process.env = { ...saved };
});

describe("API key resolution (#41208)", () => {
  it("uses the credentials file when env is unset", () => {
    writeCreds(JSON.stringify({ api_key: "sk_live_file" }));
    expect(keyOf(new AlterLab({ logger: silentLogger }))).toBe("sk_live_file");
  });

  it("env wins over the credentials file", () => {
    writeCreds(JSON.stringify({ api_key: "sk_live_file" }));
    process.env.ALTERLAB_API_KEY = "sk_live_env";
    expect(keyOf(new AlterLab({ logger: silentLogger }))).toBe("sk_live_env");
  });

  it("explicit apiKey wins over env and file", () => {
    writeCreds(JSON.stringify({ api_key: "sk_live_file" }));
    process.env.ALTERLAB_API_KEY = "sk_live_env";
    expect(
      keyOf(new AlterLab({ apiKey: "sk_live_explicit", logger: silentLogger })),
    ).toBe("sk_live_explicit");
  });

  it("throws when the file is missing", () => {
    expect(() => new AlterLab({ logger: silentLogger })).toThrow(
      /API key is required/,
    );
  });

  it("throws when the file is corrupt", () => {
    writeCreds("{not json");
    expect(() => new AlterLab({ logger: silentLogger })).toThrow(
      /API key is required/,
    );
  });
});
