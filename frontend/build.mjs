import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.dirname(fileURLToPath(import.meta.url));
const dist = path.join(root, "dist");
const assets = path.join(dist, "assets");

fs.rmSync(dist, { recursive: true, force: true });
fs.mkdirSync(assets, { recursive: true });

const tailwindCli = path.join(root, "node_modules", "tailwindcss", "lib", "cli.js");
const css = spawnSync(
  process.execPath,
  [tailwindCli, "-i", "./src/input.css", "-o", "./dist/assets/app.css", "--minify"],
  { cwd: root, stdio: "inherit" }
);
if (css.status !== 0) {
  process.exit(css.status || 1);
}

for (const name of ["index.html", "scan.html"]) {
  fs.copyFileSync(path.join(root, "src", name), path.join(dist, name));
}
for (const name of ["api.js", "index.js", "scan.js", "i18n.js", "theme.js"]) {
  fs.copyFileSync(path.join(root, "src", name), path.join(assets, name));
}

const raw = String(process.env.API_BASE_URL || process.env.REMAGNIT_API_BASE || "")
  .trim()
  .replace(/\/+$/, "");
if (!raw && process.env.NETLIFY === "true") {
  console.error("API_BASE_URL kerak. Masalan: https://remagnit-api.onrender.com");
  process.exit(1);
}
const base = raw || "http://127.0.0.1:8000";
const config = `window.API_BASE_URL = ${JSON.stringify(base)};\nwindow.REMAGNIT_API_BASE = window.API_BASE_URL;\n`;
fs.writeFileSync(path.join(dist, "config.js"), config);
console.log("Wrote dist/config.js for", base);
