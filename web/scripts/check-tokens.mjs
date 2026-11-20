// Fails if a component uses a raw colour instead of a design token.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const src = fileURLToPath(new URL("../src", import.meta.url));
const RAW = [
  [/#[0-9a-fA-F]{3,8}\b(?![\w-])/g, "hex colour"],
  [/\b(?:rgb|rgba|hsl|hsla|oklch|oklab)\(/g, "colour function"],
  [/\b(?:bg|text|border|fill|stroke|ring|from|via|to)-\[#/g, "arbitrary colour utility"],
  [/\bbg-(?:gradient|linear|radial|conic)-/g, "gradient utility"],
];

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) yield* walk(path);
    else if (/\.(tsx?|css)$/.test(name) && name !== "index.css") yield path;
  }
}

let problems = 0, files = 0;
for (const file of walk(src)) {
  files++;
  readFileSync(file, "utf8").split("\n").forEach((line, index) => {
    for (const [pattern, label] of RAW) {
      const hit = line.match(pattern);
      if (hit) { problems++; console.log(`${relative(src, file)}:${index + 1}  ${label}: ${hit[0]}`); }
    }
  });
}
console.log(problems ? `\n${problems} raw colour(s) found outside index.css` : `No raw colours in ${files} component files; all colour comes from tokens in index.css`);
process.exit(problems ? 1 : 0);
