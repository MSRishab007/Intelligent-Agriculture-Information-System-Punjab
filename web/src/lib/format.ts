export const pct = (value: number, digits = 0) => `${(value * 100).toFixed(digits)}%`;

/** Metric values are ratios except M17 (a count out of 3). */
export function metricValue(id: string, value: number): string {
  if (id === "M17") return `${value.toFixed(0)} of 3`;
  if (id === "TELEM_1") return `${value.toFixed(2)} s`;
  if (id.startsWith("TELEM")) return value.toFixed(0);
  return value.toFixed(3).replace(/0$/, "");
}

export const agentLabel = (name: string) =>
  name.replace(/_agent$/, "").replace(/_/g, " ").replace(/\b(api|rag|ocr|llm)\b/g, (m) => m.toUpperCase())
    .replace(/^./, (c) => c.toUpperCase());

export const shortTime = (iso: string) => {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso
    : date.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

/** Indian number words for large values: 17,619,000 -> "176.2 lakh". */
export function indian(value: number | null | undefined): string {
  if (value === null || value === undefined) return "n/a";
  const abs = Math.abs(value);
  if (abs >= 1e7) return `${(value / 1e7).toFixed(2)} crore`;
  if (abs >= 1e5) return `${(value / 1e5).toFixed(1)} lakh`;
  return value.toLocaleString("en-IN", { maximumFractionDigits: abs < 100 ? 1 : 0 });
}

export const fileSize = (bytes: number) =>
  bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : bytes >= 1e3 ? `${Math.round(bytes / 1e3)} kB` : `${bytes} B`;
