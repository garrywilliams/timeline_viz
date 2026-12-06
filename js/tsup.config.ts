import { defineConfig } from "tsup";

export default defineConfig([
  {
    entry: { index: "src/index.ts", react: "src/react.ts" },
    format: ["esm", "cjs"],
    dts: true,
    sourcemap: true,
    target: "es2020",
    external: ["react", "react/jsx-runtime"],
  },
  {
    // One script with React inside, for the HTML pages Python writes
    // (copied to src/timelineviz/static/promtest.js by `npm run build:python`).
    entry: { "promtest-standalone": "src/standalone.tsx" },
    format: ["iife"],
    globalName: "TimelinevizPromtest",
    noExternal: [/.*/],
    minify: true,
    target: "es2020",
    env: { NODE_ENV: "production" },
    outExtension: () => ({ js: ".js" }),
  },
]);
