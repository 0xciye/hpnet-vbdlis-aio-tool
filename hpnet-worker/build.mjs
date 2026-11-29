import * as esbuild from "esbuild";

await esbuild.build({
  entryPoints: ["src/index.ts"],
  bundle: true,
  platform: "node",
  target: "node20",
  format: "cjs",
  outfile: "dist/hpnet-worker.cjs",
  external: ["playwright-core", "playwright"],
  sourcemap: false,
  minify: false,
});

console.log("Built dist/hpnet-worker.cjs");
