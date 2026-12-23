const fs = require("fs");
const path = require("path");

const base = (process.env.REMAGNIT_API_BASE || "").replace(/\/$/, "");
if (!base && (process.env.NETLIFY === "true" || process.env.REMAGNIT_REQUIRE_API_BASE === "1")) {
  console.error("REMAGNIT_API_BASE kerak. Masalan: https://remagnit-api.onrender.com");
  process.exit(1);
}
const contents = `window.REMAGNIT_API_BASE = ${JSON.stringify(base)};\n`;
fs.writeFileSync(path.join(__dirname, "..", "js", "config.js"), contents);
console.log("Wrote js/config.js");
