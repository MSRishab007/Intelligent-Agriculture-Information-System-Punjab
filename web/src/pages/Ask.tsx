import { ArrowUp, ChevronDown, CircleStop, FileText, MapPin, Route, Search, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Card, Notice, PageTitle } from "../components/ui";
import { type District, type Health, type Source, streamEvents, type UploadResult } from "../lib/api";
import { agentLabel, cx } from "../lib/format";

interface Turn {
  id: number;
  query: string;
  answer: string;
  sources: Source[];
  trace: { step: string; detail: string }[];
  state: "streaming" | "done" | "stopped" | "error";
  error?: string;
  elapsed?: number;
  engine?: string;
  llm?: {
    model: string; text: string; state: "loading" | "streaming" | "done" | "error"; error?: string; seconds?: number;
    device?: string | null; threads?: number | null; startedAt: number;
  };
}

const SUGGESTIONS = [
  "How much wheat did Ludhiana produce in 2018?",
  "When should I sow wheat PBW 872 and at what seed rate?",
  "Tomato mandi price in Ludhiana",
  "Total rice production in Punjab in 2019",
  "What is the minimum support price of paddy?",
  "Ways to save groundwater in paddy",
];

export function Ask({ health, districts, district, onDistrict, uploads, onRemoveUpload }: {
  health: Health | null; districts: District[]; district: number | null; onDistrict: (lgd: number | null) => void;
  uploads: UploadResult[]; onRemoveUpload: (id: string) => void;
}) {
  const place = districts.find((d) => d.lgd === district)?.name ?? null;
  const attached = uploads.filter((u) => u.searchable_passages > 0);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const [highlight, setHighlight] = useState<number | null>(null);
  const abort = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const busy = turns.some((t) => t.state === "streaming");
  const current = turns.find((t) => t.id === selected) ?? turns[turns.length - 1];

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [turns.length]);

  const patch = (id: number, change: (turn: Turn) => Turn) =>
    setTurns((all) => all.map((t) => (t.id === id ? change(t) : t)));

  async function ask(text: string) {
    const query = text.trim();
    if (!query || busy) return;
    const id = Date.now();
    setDraft("");
    setSelected(id);
    setHighlight(null);
    setTurns((all) => [...all, { id, query, answer: "", sources: [], trace: [], state: "streaming" }]);
    const controller = new AbortController();
    abort.current = controller;
    try {
      await streamEvents(
        "/api/query",
        { body: JSON.stringify({ query, district: place, upload_ids: attached.map((u) => u.id) }), headers: { "Content-Type": "application/json" }, signal: controller.signal },
        (event, data) => {
          if (event === "token") patch(id, (t) => ({ ...t, answer: t.answer + data.text }));
          else if (event === "trace") patch(id, (t) => ({ ...t, trace: [...t.trace, data] }));
          else if (event === "sources") patch(id, (t) => ({ ...t, sources: data.sources }));
          else if (event === "llm_start") patch(id, (t) => ({ ...t, llm: { model: data.model, text: "", state: data.loading ? "loading" : "streaming",
                                                                          device: data.device, threads: data.threads, startedAt: Date.now() } }));
          else if (event === "llm_token") patch(id, (t) => (t.llm ? { ...t, llm: { ...t.llm, state: "streaming", text: t.llm.text + data.text } } : t));
          else if (event === "llm_done") patch(id, (t) => (t.llm ? { ...t, llm: { ...t.llm, state: "done", seconds: data.seconds } } : t));
          else if (event === "llm_error") patch(id, (t) => (t.llm ? { ...t, llm: { ...t.llm, state: "error", error: data.message } } : t));
          else if (event === "error") patch(id, (t) => ({ ...t, state: "error", error: data.message }));
          else if (event === "done") patch(id, (t) => (t.state === "error" ? t : { ...t, state: "done", elapsed: data.elapsed_sec, engine: data.engine }));
        },
      );
      patch(id, (t) => (t.state === "streaming" ? { ...t, state: "done" } : t));
    } catch (error) {
      if (controller.signal.aborted) patch(id, (t) => ({ ...t, state: "stopped" }));
      else patch(id, (t) => ({ ...t, state: "error", error: error instanceof Error ? error.message : "The request failed." }));
    }
  }

  return (
    <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_22rem] lg:gap-8">
      <div className="flex min-w-0 flex-col">
        <PageTitle
          title="Ask about farming in Punjab"
          lead="Answers quote the PAU handbooks, Punjabi farm bulletins, mandi prices and district records, with the source beside each line. A model then writes a short answer from those same sources, shown in violet below the quotes. Neither is advice written for your field."
        />

        {turns.length === 0 ? (
          <div>
            <p className="text-sm font-medium text-muted">Try one of these</p>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2">
              {SUGGESTIONS.map((s) => (
                <li key={s}>
                  <button onClick={() => ask(s)} className="min-h-11 w-full rounded-md border border-line bg-surface px-4 py-3 text-left text-sm text-ink shadow-card transition-colors duration-(--dur-fast) hover:border-accent hover:bg-accent-soft">
                    {s}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <ol className="space-y-6" aria-live="polite">
            {turns.map((turn) => (
              <li key={turn.id} className="animate-rise">
                <p className="ml-auto w-fit max-w-[85%] rounded-lg rounded-br-sm bg-accent px-4 py-2.5 text-accent-ink">{turn.query}</p>
                <Card as="article" className={cx("mt-3 p-5", current?.id === turn.id && "lg:border-accent")}>
                  <TraceLine turn={turn} />
                  <Answer turn={turn} onCite={(n) => { setSelected(turn.id); setHighlight(n); }} />
                  {turn.llm && <Generated turn={turn} onCite={(n) => { setSelected(turn.id); setHighlight(n); }} />}
                  {turn.state === "error" && <Notice tone="danger" title="The answer could not be completed">{turn.error}</Notice>}
                  {turn.state === "stopped" && <p className="mt-3 text-sm text-muted">Stopped before the answer finished.</p>}
                  {turn.state === "done" && (
                    <p className="tabular mt-4 border-t border-line pt-3 text-xs text-muted">
                      {turn.sources.length} {turn.sources.length === 1 ? "source" : "sources"}, {turn.elapsed?.toFixed(2)} s, {turn.engine === "pipeline" ? "full pipeline" : turn.llm?.state === "done" ? `quotes from the sources; summary written by ${turn.llm.model}` : "quoted from the sources, not generated"}
                    </p>
                  )}
                  {/* Phone: sources live under the answer */}
                  {turn.sources.length > 0 && (
                    <details className="group mt-3 lg:hidden">
                      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-1 text-sm font-semibold text-accent">
                        Show {turn.sources.length} {turn.sources.length === 1 ? "source" : "sources"} <ChevronDown aria-hidden className="size-4 transition-transform duration-(--dur-fast) group-open:rotate-180" />
                      </summary>
                      <SourceList sources={turn.sources} highlight={current?.id === turn.id ? highlight : null} />
                    </details>
                  )}
                </Card>
              </li>
            ))}
          </ol>
        )}
        <div ref={endRef} className="h-4" />

        <form
          onSubmit={(e) => { e.preventDefault(); ask(draft); }}
          className="sticky bottom-[4.75rem] z-20 mt-4 rounded-lg border border-line-strong bg-surface p-2 shadow-raised focus-within:border-accent lg:bottom-6"
        >
          {/* What the question is asked about: a district and any files the visitor uploaded */}
          <div className="flex flex-wrap items-center gap-2 px-1 pb-2">
            <label htmlFor="ask-district" className="sr-only">District to focus on</label>
            <span className="relative">
              <MapPin aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-accent" />
              <select id="ask-district" value={district ?? ""} onChange={(e) => onDistrict(e.target.value ? Number(e.target.value) : null)}
                      className="min-h-9 appearance-none rounded-pill border border-line bg-surface-sunk py-1 pl-7 pr-3 text-xs font-medium text-ink outline-none focus:border-accent">
                <option value="">All of Punjab</option>
                {districts.map((d) => <option key={d.lgd} value={d.lgd}>{d.name}</option>)}
              </select>
            </span>
            {attached.map((u) => (
              <span key={u.id} className="flex min-h-9 items-center gap-1.5 rounded-pill bg-accent-soft py-1 pl-2.5 pr-1 text-xs font-medium text-accent-strong">
                <FileText aria-hidden className="size-3.5" /><span className="max-w-36 truncate">{u.name}</span>
                <button type="button" onClick={() => onRemoveUpload(u.id)} aria-label={`Stop using ${u.name}`} className="flex size-7 items-center justify-center rounded-pill hover:bg-accent hover:text-accent-ink">
                  <X aria-hidden className="size-3.5" />
                </button>
              </span>
            ))}
          </div>
          <div className="flex items-end gap-2">
          <label htmlFor="question" className="sr-only">Your question</label>
          <textarea
            id="question" rows={1} value={draft} maxLength={600}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(draft); } }}
            placeholder="Ask about a crop, district, price or advisory"
            className="max-h-40 min-h-11 flex-1 resize-none bg-transparent px-3 py-2.5 text-ink outline-none placeholder:text-muted"
          />
          {busy ? (
            <button type="button" onClick={() => abort.current?.abort()} className="flex size-11 shrink-0 items-center justify-center rounded-md border border-danger text-danger hover:bg-danger-soft" aria-label="Stop answering">
              <CircleStop aria-hidden className="size-5" />
            </button>
          ) : (
            <button type="submit" disabled={!draft.trim()} className="flex size-11 shrink-0 items-center justify-center rounded-md bg-accent text-accent-ink transition-transform duration-(--dur-fast) ease-spring hover:bg-accent-strong active:scale-95 disabled:bg-line disabled:text-muted" aria-label="Ask">
              <ArrowUp aria-hidden className="size-5" />
            </button>
          )}
          </div>
        </form>
      </div>

      {/* Desktop: trace and sources for the selected answer stay in view */}
      <aside className="hidden lg:block">
        <div className="sticky top-10 space-y-4">
          <Card className="p-5">
            <h2 className="text-base font-semibold">How this was answered</h2>
            {current ? (
              <ol className="mt-3 space-y-3">
                {current.trace.map((step, i) => (
                  <li key={i} className="flex gap-3 text-sm">
                    <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-pill bg-accent-soft text-accent-strong">
                      {step.step === "route" ? <Route aria-hidden className="size-3.5" /> : step.step === "generate" ? <Sparkles aria-hidden className="size-3.5" /> : <Search aria-hidden className="size-3.5" />}
                    </span>
                    <span className="text-ink">{step.detail}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="mt-2 text-sm text-muted">
                Each question is matched against {health?.index.passages.toLocaleString() ?? "the"} passages and records, and answered with the lines that fit best. Choose a district under the question box to focus on it.
              </p>
            )}
          </Card>
          {current && current.sources.length > 0 && (
            <Card className="p-5">
              <h2 className="text-base font-semibold">Sources</h2>
              <SourceList sources={current.sources} highlight={highlight} />
            </Card>
          )}
        </div>
      </aside>
    </div>
  );
}

function TraceLine({ turn }: { turn: Turn }) {
  const route = turn.trace.find((t) => t.step === "route");
  if (!route) return null;
  return <p className="mb-3 flex items-center gap-2 text-xs text-muted"><Route aria-hidden className="size-3.5" />{route.detail}</p>;
}

function Answer({ turn, onCite }: { turn: Turn; onCite: (n: number) => void }) {
  if (!turn.answer && turn.state === "streaming") {
    return <p className="text-muted">Searching the corpus<span className="animate-caret">…</span></p>;
  }
  const paragraphs = turn.answer.split(/\n\n+/);
  return (
    <div className="max-w-[70ch] space-y-3 text-ink">
      {paragraphs.map((paragraph, p) => (
        <p key={p}>
          {paragraph.split(/(\[\d+\])/).map((part, i) => {
            const cite = part.match(/^\[(\d+)\]$/);
            if (!cite) return <span key={i}>{part}</span>;
            const n = Number(cite[1]);
            return (
              <button key={i} onClick={() => onCite(n)} className="tabular mx-0.5 inline-flex min-w-6 items-center justify-center rounded-sm bg-accent-soft px-1.5 align-baseline text-xs font-semibold text-accent-strong hover:bg-accent hover:text-accent-ink" aria-label={`Source ${n}`}>
                {n}
              </button>
            );
          })}
          {turn.state === "streaming" && !turn.llm && p === paragraphs.length - 1 && (
            <span aria-hidden className="ml-0.5 inline-block h-4 w-2 animate-caret bg-accent align-text-bottom" />
          )}
        </p>
      ))}
    </div>
  );
}

function Cited({ text, onCite, tone }: { text: string; onCite: (n: number) => void; tone: "accent" | "ai" }) {
  const chip = tone === "ai"
    ? "bg-surface text-ai-strong ring-1 ring-ai/40 hover:bg-ai hover:text-accent-ink"
    : "bg-accent-soft text-accent-strong hover:bg-accent hover:text-accent-ink";
  return (
    <>
      {text.split(/(\[\d+\])/).map((part, i) => {
        const cite = part.match(/^\[(\d+)\]$/);
        if (!cite) return <span key={i}>{part}</span>;
        const n = Number(cite[1]);
        return (
          <button key={i} onClick={() => onCite(n)} className={cx("tabular mx-0.5 inline-flex min-w-6 items-center justify-center rounded-sm px-1.5 align-baseline text-xs font-semibold", chip)} aria-label={`Source ${n}`}>
            {n}
          </button>
        );
      })}
    </>
  );
}

/** The model-written answer, streamed under the quoted one and kept visibly separate from it. */
function Generated({ turn, onCite }: { turn: Turn; onCite: (n: number) => void }) {
  const llm = turn.llm!;
  const paragraphs = llm.text.trim().split(/\n\n+/).filter(Boolean);
  const working = llm.state === "loading" || llm.state === "streaming";
  const onCpu = llm.device === "cpu";
  return (
    <section aria-label="Generated answer" className="mt-5 rounded-md border border-ai/30 bg-ai-soft p-4">
      <p className="flex flex-wrap items-center gap-2 text-xs font-semibold text-ai-strong">
        <Sparkles aria-hidden className="size-3.5 text-ai" />
        Written by {llm.model} from the sources above
        {llm.state === "done" && llm.seconds !== undefined && (
          <span className="tabular font-normal">· {llm.seconds.toFixed(1)} s{onCpu ? " on CPU" : ""}</span>
        )}
        {working && <span className="tabular font-normal">· <Elapsed since={llm.startedAt} /></span>}
      </p>
      {working && onCpu && (
        <p className="mt-2 text-sm text-muted">
          This model runs on a CPU{llm.threads ? ` (${llm.threads} ${llm.threads === 1 ? "core" : "cores"})` : ""}, not a GPU, so the
          written answer can take a few minutes. The quoted answer and sources above are already complete.
        </p>
      )}
      {llm.state === "loading" && !llm.text && (
        <p className="mt-2 text-sm text-ink">Loading the model; the first answer takes longer<span className="animate-caret">…</span></p>
      )}
      {llm.state === "error" ? (
        <p className="mt-2 text-sm text-ink">{llm.error}</p>
      ) : (
        <div className="mt-2 max-w-[70ch] space-y-3 text-ink">
          {paragraphs.map((paragraph, p) => (
            <p key={p}>
              <Cited text={paragraph} onCite={onCite} tone="ai" />
              {llm.state === "streaming" && p === paragraphs.length - 1 && (
                <span aria-hidden className="ml-0.5 inline-block h-4 w-2 animate-caret bg-ai align-text-bottom" />
              )}
            </p>
          ))}
          {llm.state === "streaming" && paragraphs.length === 0 && <p className="text-sm text-muted">Writing<span className="animate-caret">…</span></p>}
        </div>
      )}
      <p className="mt-3 text-xs text-muted">Generated text can be wrong. Check each number against the quoted lines and sources.</p>
    </section>
  );
}

/** Seconds since `since`, updated every second while mounted. */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <>{Math.max(0, Math.floor((now - since) / 1000))} s</>;
}

function SourceList({ sources, highlight }: { sources: Source[]; highlight: number | null }) {
  return (
    <ol className="mt-3 space-y-3">
      {sources.map((source) => (
        <li key={source.n} className={cx("rounded-md border p-3 text-sm transition-colors duration-(--dur-base)", highlight === source.n ? "border-accent bg-accent-soft" : "border-line bg-surface")}>
          <div className="flex items-start gap-2">
            <span className="tabular flex size-6 shrink-0 items-center justify-center rounded-sm bg-accent-soft text-xs font-semibold text-accent-strong">{source.n}</span>
            <div className="min-w-0">
              <p className="font-medium text-ink">{source.source}</p>
              <p className="mt-0.5 break-all text-xs text-muted">{source.locator}</p>
            </div>
          </div>
          <p className="mt-2 line-clamp-3 text-xs text-muted">{source.excerpt}</p>
          <div className="mt-2"><Badge tone={source.group === "upload" ? "accent" : "neutral"} icon={false}>{source.group === "upload" ? "Your file" : agentLabel(source.agent)}</Badge></div>
        </li>
      ))}
    </ol>
  );
}
