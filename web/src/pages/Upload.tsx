import { FileSpreadsheet, FileText, FileUp, Image, Languages, MessageSquareText, ShieldCheck, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { RankBars } from "../components/charts";
import { OcrResult } from "../components/OcrResult";
import { Badge, Button, Card, CardHeader, Notice, Spinner, Stat } from "../components/ui";
import { type UploadResult, type UploadTable, uploadFile } from "../lib/api";
import { cropTone, SOIL_CHIP, WATER, WEATHER_CHIP } from "../lib/colors";
import { cx, fileSize } from "../lib/format";

const KIND: Record<UploadResult["kind"], { label: string; icon: typeof FileText }> = {
  table: { label: "Table", icon: FileSpreadsheet },
  document: { label: "Document", icon: FileText },
  text: { label: "Text", icon: FileText },
  image: { label: "Image", icon: Image },
  punjabi_document: { label: "Punjabi document", icon: Languages },
  unknown: { label: "Unrecognised", icon: FileText },
};
const SAMPLES = [{ name: "3_p.pdf", label: "Changi Kheti magazine, March 2022 (Punjabi PDF)", pages: "1-6" }];

export function Upload({ uploads, onAdd, onRemove, onAsk }: {
  uploads: UploadResult[]; onAdd: (result: UploadResult) => void; onRemove: (id: string) => void; onAsk: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);

  const input = useRef<HTMLInputElement>(null);
  const current = uploads.find((u) => u.id === openId) ?? uploads[uploads.length - 1];

  async function send(args: { file?: File; sample?: string; pages?: string }) {
    setBusy(args.file?.name ?? args.sample ?? "file");
    setError(null);
    try {
      const result = await uploadFile(args);
      onAdd(result);
      setOpenId(result.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The upload failed.");
    } finally {
      setBusy(null);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <>
      <div className="mb-6 lg:mb-8">
        <h1 className="text-2xl font-semibold text-ink lg:text-3xl">Bring your own data</h1>
        <p className="mt-2 max-w-[65ch] text-muted">
          Upload a spreadsheet, a report, a scan or a photo. You get a summary of what is in it, and you can ask questions about it alongside the Punjab records.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="grid grid-cols-1 content-start gap-4">
          <label
            htmlFor="upload-input"
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); const file = e.dataTransfer.files[0]; if (file) send({ file }); }}
            className={cx("flex cursor-pointer flex-col items-center gap-3 rounded-lg border-2 border-dashed bg-surface px-6 py-10 text-center transition-colors duration-(--dur-fast)",
              dragging ? "border-accent bg-accent-soft" : "border-line-strong hover:border-accent hover:bg-surface-sunk", busy && "pointer-events-none opacity-60")}
          >
            <span className="flex size-12 items-center justify-center rounded-pill bg-accent-soft text-accent-strong"><FileUp aria-hidden className="size-6" /></span>
            <span className="font-display text-lg font-semibold text-ink">{busy ? `Reading ${busy}…` : "Choose a file or drop it here"}</span>
            <span className="text-sm text-muted">CSV, Excel, JSON, PDF, Word, text, web pages and images. Up to 40 MB.</span>
            <input ref={input} id="upload-input" type="file" className="sr-only" disabled={!!busy}
                   onChange={(e) => { const file = e.target.files?.[0]; if (file) send({ file }); }} />
          </label>
          {busy && <Spinner label="Scans and Punjabi PDFs can take up to a minute" />}
          {error && <Notice tone="danger" title="That file could not be uploaded">{error}</Notice>}

          <p className="flex items-start gap-2 text-xs text-muted">
            <ShieldCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-success" />
            Your file is saved on this site's server so you can return to it from this browser. Only you can open or ask about it, and Remove deletes it from the server.
          </p>

          <div>
            <p className="text-sm font-medium text-ink">No file to hand?</p>
            {SAMPLES.map((s) => (
              <button key={s.name} disabled={!!busy} onClick={() => send({ sample: s.name, pages: s.pages })}
                      className="mt-2 min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-left text-sm text-ink hover:bg-surface-sunk disabled:opacity-60">
                Try the {s.label}
              </button>
            ))}
          </div>

          {uploads.length > 0 && (
            <Card className="p-4">
              <h2 className="text-base font-semibold">Your files</h2>
              <ul className="mt-2 divide-y divide-line">
                {uploads.map((u) => {
                  const Icon = KIND[u.kind].icon;
                  return (
                    <li key={u.id} className="flex items-center gap-2 py-2">
                      <button onClick={() => setOpenId(u.id)} aria-current={current?.id === u.id}
                              className={cx("flex min-h-11 min-w-0 flex-1 items-center gap-2 rounded-sm text-left text-sm", current?.id === u.id ? "font-semibold text-accent-strong" : "text-ink")}>
                        <Icon aria-hidden className="size-4 shrink-0" /><span className="truncate">{u.name}</span>
                      </button>
                      <button onClick={() => onRemove(u.id)} aria-label={`Remove ${u.name}`} className="flex size-11 shrink-0 items-center justify-center rounded-md text-muted hover:bg-danger-soft hover:text-danger">
                        <Trash2 aria-hidden className="size-4" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </Card>
          )}
        </div>

        <div className="min-w-0">
          {!current && !busy && <Formats />}
          {current && <Summary key={current.id} result={current} sample={current.sample} onAsk={onAsk} />}
        </div>
      </div>
    </>
  );
}

function Formats() {
  const rows = [
    { tone: cropTone("Rice (Paddy)").chip, icon: FileSpreadsheet, title: "Tables", text: "CSV, TSV, Excel and JSON. You get every column's type and range, and if one column holds Punjab district names, totals by district." },
    { tone: WATER.chip, icon: FileText, title: "Documents", text: "PDF, Word, text and saved web pages. The text is extracted so you can search and ask about it." },
    { tone: WEATHER_CHIP, icon: Languages, title: "Punjabi scans and magazines", text: "Gurmukhi is recovered from scans and old-font PDFs, with a list of farming terms and their English meanings." },
    { tone: SOIL_CHIP, icon: Image, title: "Photos", text: "PNG, JPG, TIFF and WebP are read with Punjabi and English text recognition." },
  ];
  return (
    <Card className="p-6 lg:p-8">
      <h2 className="text-lg font-semibold">What you can upload</h2>
      <ul className="mt-4 grid gap-5 sm:grid-cols-2">
        {rows.map(({ icon: Icon, title, text, tone }) => (
          <li key={title} className="flex gap-3">
            <span className={cx("flex size-10 shrink-0 items-center justify-center rounded-md", tone)}><Icon aria-hidden className="size-5" /></span>
            <div><p className="font-semibold text-ink">{title}</p><p className="mt-1 text-sm text-muted">{text}</p></div>
          </li>
        ))}
      </ul>
      <p className="mt-6 text-sm text-muted">Any other file is identified by its contents. If it cannot be read, you are told which formats to export it to.</p>
    </Card>
  );
}

function Summary({ result, sample, onAsk }: { result: UploadResult; sample: string | null; onAsk: () => void }) {
  const kind = KIND[result.kind];
  return (
    <div className="grid animate-rise grid-cols-1 gap-6">
      <Card>
        <CardHeader
          title={result.name}
          hint={<><Badge tone={result.kind === "unknown" ? "warn" : "accent"} icon={result.kind === "unknown"}>{kind.label}</Badge> {fileSize(result.size)}{result.detected ? `, ${result.detected}` : ""}{result.saved ? ", saved" : ""}</>}
          action={result.searchable_passages > 0 && (
            <Button onClick={onAsk}><MessageSquareText aria-hidden className="size-4" />Ask about this file</Button>
          )}
        />
        <div className="space-y-3 px-5 pb-5 pt-4 lg:px-6">
          {result.kind === "unknown" && <Notice tone="warn" title="This file could not be read">{result.notes.join(" ")}</Notice>}
          {result.kind !== "unknown" && result.notes.map((note) => <p key={note} className="text-sm text-muted">{note}</p>)}
          {result.text && (
            <>
              <dl className="grid grid-cols-3 gap-4">
                <Stat label="Words" value={result.text.words.toLocaleString("en-IN")} />
                <Stat label="Language" value={<span className="text-lg">{result.text.language}</span>} />
                <Stat label="Read from" value={<span className="text-lg">{result.text.how}</span>} />
              </dl>
              <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-md bg-surface-sunk p-4 font-sans text-sm leading-6 text-ink">{result.text.preview}{result.text.characters > result.text.preview.length ? "\n…" : ""}</pre>
            </>
          )}
          {result.table && <TableSummary table={result.table} />}
        </div>
      </Card>
      {result.ocr && <OcrResult result={result.ocr} sample={sample} />}
    </div>
  );
}

function TableSummary({ table }: { table: UploadTable }) {
  const numeric = Object.keys(table.by_district);
  const [column, setColumn] = useState(numeric[0] ?? "");
  const [mode, setMode] = useState<"sum" | "mean">("sum");
  return (
    <>
      <dl className="grid grid-cols-3 gap-4">
        <Stat label="Rows" value={table.rows.toLocaleString("en-IN")} sub={table.label} />
        <Stat label="Columns" value={table.columns.length} sub={`${table.columns.filter((c) => c.type === "number").length} numeric`} />
        <Stat label="Districts matched" value={table.districts_matched || "None"} sub={table.district_column ? `in "${table.district_column}"` : "No district column found"} />
      </dl>

      {column && (
        <section className="rounded-md bg-surface-sunk p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-sans text-sm font-semibold tracking-normal text-ink">By district</h3>
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="by-column" className="sr-only">Column</label>
              <select id="by-column" value={column} onChange={(e) => setColumn(e.target.value)}
                      className="min-h-10 rounded-md border border-line-strong bg-surface px-2 text-sm text-ink outline-none focus:border-accent">
                {numeric.map((name) => <option key={name}>{name}</option>)}
              </select>
              <div role="group" aria-label="Aggregate" className="inline-flex rounded-md border border-line-strong bg-surface p-0.5">
                {(["sum", "mean"] as const).map((m) => (
                  <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}
                          className={cx("min-h-9 rounded-sm px-3 text-sm font-medium", mode === m ? "bg-accent text-accent-ink" : "text-muted")}>
                    {m === "sum" ? "Total" : "Average"}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <div className="mt-4">
            <RankBars rows={[...table.by_district[column]].sort((a, b) => b[mode] - a[mode]).slice(0, 12).map((r) => ({ label: r.district, value: r[mode], note: r.rows > 1 ? `(${r.rows} rows)` : undefined }))}
                      format={(v) => v.toLocaleString("en-IN", { maximumFractionDigits: 2 })} />
          </div>
        </section>
      )}

      <section>
        <h3 className="font-sans text-sm font-semibold tracking-normal text-ink">Columns</h3>
        <ul className="mt-2 grid gap-2 sm:grid-cols-2">
          {table.columns.slice(0, 24).map((c) => (
            <li key={c.name} className="rounded-md border border-line p-3 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-medium text-ink">{c.name}</span>
                <Badge tone={c.type === "number" ? "accent" : "neutral"} icon={false}>{c.type === "number" ? "Number" : "Text"}</Badge>
              </div>
              <p className="tabular mt-1 truncate text-xs text-muted">
                {c.type === "number"
                  ? `${c.min?.toLocaleString("en-IN")} to ${c.max?.toLocaleString("en-IN")}, average ${c.mean?.toLocaleString("en-IN")}`
                  : `${c.distinct} distinct: ${c.examples?.join(", ")}`}
              </p>
            </li>
          ))}
        </ul>
        {table.columns.length > 24 && <p className="mt-2 text-xs text-muted">{table.columns.length - 24} more columns not shown.</p>}
      </section>

      <section>
        <h3 className="font-sans text-sm font-semibold tracking-normal text-ink">First rows</h3>
        <div className="mt-2 overflow-x-auto rounded-md border border-line">
          <table className="tabular w-full text-left text-sm">
            <thead className="bg-surface-sunk text-muted">
              <tr>{table.header.slice(0, 12).map((h) => <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-line">
              {table.preview.slice(0, 12).map((row, i) => (
                <tr key={i}>{table.header.slice(0, 12).map((_, j) => <td key={j} className="max-w-48 truncate whitespace-nowrap px-3 py-2 text-ink">{String(row[j] ?? "")}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
