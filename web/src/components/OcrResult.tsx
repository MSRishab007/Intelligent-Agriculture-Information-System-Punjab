import { Download } from "lucide-react";
import { useMemo, useState } from "react";
import { type OcrResult as OcrData, previewUrl, type VocabEntry } from "../lib/api";
import { cx, pct } from "../lib/format";
import { Badge, Button, Card, CardHeader, Notice, Stat } from "./ui";

const STRATEGY: Record<string, { label: string; tone: "accent" | "success" | "warn" }> = {
  unicode_text_layer: { label: "Unicode text layer", tone: "success" },
  legacy_font_map: { label: "Legacy font map", tone: "accent" },
  raster_ocr: { label: "Raster OCR", tone: "warn" },
};
type Filter = "all" | "glossed" | "unglossed";

/** Recognised Punjabi text and the farming vocabulary found in it. `sample` enables page previews for corpus files. */
export function OcrResult({ result, sample }: { result: OcrData; sample: string | null }) {
  const [tab, setTab] = useState<"vocabulary" | "text">("vocabulary");
  const [filter, setFilter] = useState<Filter>("glossed");
  const [category, setCategory] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(result.pages[0]?.page ?? 1);
  const [limit, setLimit] = useState(40);
  const s = result.summary;

  const rows = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return result.vocabulary.filter((e) =>
      (filter === "all" || (filter === "glossed") === !!e.english) &&
      (!category || e.category === category) &&
      (!needle || e.term.includes(needle) || e.roman.includes(needle) || (e.english ?? "").toLowerCase().includes(needle)));
  }, [result, filter, category, search]);

  if (result.status !== "COMPLETE") {
    return <Notice tone="warn" title="No Gurmukhi text was found">The pages may be artwork or photographs without readable text. Try other pages.</Notice>;
  }
  const active = result.pages.find((p) => p.page === page) ?? result.pages[0];

  return (
    <Card>
      <CardHeader
        title={result.source}
        hint={`Run ${result.run_id}, ${result.pages.length} pages in ${result.elapsed_sec} s.`}
        action={
          <div className="flex gap-2">
            <Button variant="quiet" onClick={() => download(`${result.source}.vocabulary.csv`, toCsv(result.vocabulary), "text/csv")}><Download aria-hidden className="size-4" />CSV</Button>
            <Button variant="quiet" onClick={() => download(`${result.source}.ocr.json`, JSON.stringify(result, null, 2), "application/json")}><Download aria-hidden className="size-4" />JSON</Button>
          </div>
        }
      />
      <dl className="grid grid-cols-2 gap-4 px-5 pt-5 sm:grid-cols-4 lg:px-6">
        <Stat label="Gurmukhi words" value={s.tokens.toLocaleString()} />
        <Stat label="Distinct terms" value={s.unique_terms.toLocaleString()} />
        <Stat label="Glossed terms" value={s.glossed_terms} sub={`${s.unglossed_terms.toLocaleString()} not in the lexicon`} />
        <Stat label="Lexicon coverage" value={pct(s.glossary_token_coverage)} sub="Of content words" />
      </dl>

      <div role="tablist" aria-label="Result view" className="mt-5 flex gap-1 border-b border-line px-5 lg:px-6">
        {(["vocabulary", "text"] as const).map((id) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                  className={cx("-mb-px min-h-11 border-b-2 px-3 text-sm font-semibold", tab === id ? "border-accent text-accent" : "border-transparent text-muted hover:text-ink")}>
            {id === "vocabulary" ? "Vocabulary" : "Recognised text"}
          </button>
        ))}
      </div>

      {tab === "vocabulary" ? (
        <div className="px-5 pb-5 pt-4 lg:px-6">
          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Filter terms" className="flex rounded-md border border-line-strong p-0.5">
              {(["glossed", "unglossed", "all"] as const).map((f) => (
                <button key={f} aria-pressed={filter === f} onClick={() => { setFilter(f); if (f === "unglossed") setCategory(null); }}
                        className={cx("min-h-10 rounded-sm px-3 text-sm font-medium capitalize", filter === f ? "bg-accent text-accent-ink" : "text-muted hover:text-ink")}>
                  {f}
                </button>
              ))}
            </div>
            <label className="sr-only" htmlFor="vocab-search">Search terms</label>
            <input id="vocab-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search term or meaning"
                   className="min-h-11 min-w-0 flex-1 rounded-md border border-line-strong bg-surface px-3 text-sm text-ink outline-none focus:border-accent sm:max-w-64" />
          </div>
          {filter !== "unglossed" && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {Object.entries(s.by_category).map(([name, count]) => (
                <button key={name} aria-pressed={category === name} onClick={() => setCategory(category === name ? null : name)}
                        className={cx("tabular min-h-9 rounded-pill border px-3 text-xs font-medium", category === name ? "border-accent bg-accent-soft text-accent-strong" : "border-line text-muted hover:text-ink")}>
                  {name.replace("_", " and ")} {count}
                </button>
              ))}
            </div>
          )}
          <p className="mt-3 text-xs text-muted" aria-live="polite">{rows.length.toLocaleString()} terms{result.vocabulary_total > result.vocabulary.length ? ` (top ${result.vocabulary.length} of ${result.vocabulary_total.toLocaleString()} loaded)` : ""}</p>
          <VocabTable rows={rows.slice(0, limit)} />
          {rows.length > limit && (
            <Button variant="quiet" className="mt-4 w-full sm:w-auto" onClick={() => setLimit(limit + 80)}>
              Show more ({(rows.length - limit).toLocaleString()} left)
            </Button>
          )}
        </div>
      ) : (
        <div className="px-5 pb-5 pt-4 lg:px-6">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Page">
            {result.pages.map((p) => (
              <button key={p.page} aria-pressed={p.page === active.page} onClick={() => setPage(p.page)}
                      className={cx("tabular min-h-10 min-w-10 rounded-md border px-2 text-sm font-medium", p.page === active.page ? "border-accent bg-accent-soft text-accent-strong" : "border-line-strong text-ink hover:bg-surface-sunk")}>
                {p.page}
              </button>
            ))}
          </div>
          <p className="mt-3 text-sm text-muted">
            <Badge tone={STRATEGY[active.strategy]?.tone ?? "accent"} icon={false}>{STRATEGY[active.strategy]?.label ?? active.strategy}</Badge>{" "}
            {active.reason}.
          </p>
          <div className={cx("mt-4 grid gap-4", sample && "md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]")}>
            {sample && (
              <img src={previewUrl(sample, active.page)} alt={`Page ${active.page} of ${sample} as scanned`} loading="lazy"
                   className="w-full rounded-md border border-line bg-surface-sunk" />
            )}
            <pre lang="pa" className="max-h-[36rem] overflow-auto whitespace-pre-wrap rounded-md bg-surface-sunk p-4 font-gurmukhi text-sm leading-7 text-ink">
              {active.text}{active.truncated ? "\n…" : ""}
            </pre>
          </div>
        </div>
      )}
    </Card>
  );
}

function VocabTable({ rows }: { rows: VocabEntry[] }) {
  if (!rows.length) return <p className="mt-6 text-sm text-muted">No terms match. Clear the search or switch the filter to All.</p>;
  return (
    <>
      {/* Desktop and tablet: table */}
      <div className="mt-3 hidden overflow-x-auto sm:block">
        <table className="w-full text-left text-sm">
          <thead className="bg-surface-sunk text-muted">
            <tr>
              <th className="rounded-l-sm px-3 py-2 font-medium">Term</th><th className="px-3 font-medium">Reads as</th><th className="px-3 font-medium">English</th>
              <th className="px-3 font-medium">Category</th><th className="px-3 text-right font-medium">Count</th><th className="rounded-r-sm px-3 font-medium">Pages</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {rows.map((e) => (
              <tr key={e.term}>
                <td lang="pa" className="px-3 py-2 text-base font-medium text-ink">{e.term}</td>
                <td className="px-3 text-muted">{e.roman}</td>
                <td className="px-3 text-ink">{e.english ?? <span className="text-muted">Not in lexicon</span>}</td>
                <td className="px-3 text-muted">{e.category?.replace("_", " and ") ?? ""}</td>
                <td className="tabular px-3 text-right font-semibold text-ink">{e.count}</td>
                <td className="tabular px-3 text-muted" title={e.locator}>{e.pages.slice(0, 6).join(", ")}{e.pages.length > 6 ? "…" : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* Phone: one entry per term */}
      <ul className="mt-3 divide-y divide-line sm:hidden">
        {rows.map((e) => (
          <li key={e.term} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 py-3">
            <p><span lang="pa" className="text-lg font-medium text-ink">{e.term}</span> <span className="text-sm text-muted">{e.roman}</span></p>
            <p className="tabular text-sm font-semibold text-ink">{e.count}×</p>
            <p className="text-sm text-ink">{e.english ?? <span className="text-muted">Not in lexicon</span>}</p>
            <p className="tabular text-xs text-muted">p. {e.pages.slice(0, 4).join(", ")}{e.pages.length > 4 ? "…" : ""}</p>
          </li>
        ))}
      </ul>
    </>
  );
}

function toCsv(entries: VocabEntry[]): string {
  const quote = (v: string | number | null) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = entries.map((e) => [e.term, e.roman, e.english, e.category, e.count, e.pages.join(" "), e.locator].map(quote).join(","));
  return "﻿" + ["term,roman,english,category,count,pages,locator", ...lines].join("\n");
}

function download(name: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type: `${type};charset=utf-8` }));
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  link.click();
  URL.revokeObjectURL(url);
}
