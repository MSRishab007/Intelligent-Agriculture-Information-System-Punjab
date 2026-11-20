// Reads the colour tokens out of src/index.css so the checks never drift from the source.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const cssPath = fileURLToPath(new URL("../src/index.css", import.meta.url));

export function readTokens() {
  const css = readFileSync(cssPath, "utf8");
  const tokens = {};
  for (const [, name, value] of css.matchAll(/--color-([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)) tokens[name] = value;
  return tokens;
}

export function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
