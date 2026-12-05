import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";
import pkg from "../package.json";

describe("package.json", () => {
  it("exports itself, so tools can read name and version", () => {
    expect(pkg.exports["./package.json"]).toBe("./package.json");
  });
  it("is resolvable through the exports map", () => {
    const require = createRequire(import.meta.url);
    // Self-reference by package name resolves through "exports".
    expect(require(`${pkg.name}/package.json`).version).toBe(pkg.version);
  });
});
