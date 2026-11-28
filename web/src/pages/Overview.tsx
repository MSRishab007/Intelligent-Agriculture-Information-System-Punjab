import { ArrowRight, Check, Equal, X } from "lucide-react";
import { useState } from "react";
import { AdapterChart, BulletBar, ScoreBar } from "../components/charts";
import { Badge, Card, CardHeader, PageTitle, Stat } from "../components/ui";
import type { Metric, Overview as OverviewData } from "../lib/api";
import { agentLabel, cx, metricValue, pct } from "../lib/format";

const statusBadge = {
  met: { tone: "success", text: "Target met" },
  partial: { tone: "warn", text: "Partial" },
  below: { tone: "danger", text: "Below floor" },
} as const;

export function Overview({ data, onOpenPipeline }: { data: OverviewData; onOpenPipeline: () => void }) {
  const failing = data.checks.filter((c) => !c.ok);
  const headline = data.metrics.filter(
    (m) => m.attainment !== null && (m.scope === "end_to_end" || m.scope === "surprise"),
  );
  const areas = [...new Set(headline.map((m) => m.area ?? "Other"))];
  const agents = data.agents.filter((a) => a.f1 !== undefined);
  const missing = data.required.filter((r) => !r.present);

  return (
    <>
      <PageTitle
        title="Evaluation evidence"
        lead="What eval/run_eval.py measured, and whether the files in this repository still agree with it. Every number is read from eval/, logs/ and docs/ when the page loads."
      />

      {/* Signature element: the reported score set against the evidence ledger */}
      <Card className="overflow-hidden lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]" aria-label="Reported score and evidence checks">
        <div className="border-b border-line p-5 lg:border-b-0 lg:border-r lg:p-8">
          <p className="text-sm font-medium text-muted">Measured metrics earn</p>
          <p className="tabular mt-2 font-display text-4xl font-semibold text-ink">
            {data.score.earned.toFixed(data.score.earned % 1 ? 1 : 0)}
            <span className="text-2xl font-medium text-muted"> of {data.score.available} points</span>
          </p>
          <p className="mt-3 max-w-[42ch] text-sm text-muted">
            Points for M1 to M17 under the rubric's floor-to-target scaling, from eval/phase2_metrics.csv.{" "}
            {data.score.targets_met} of {data.score.targets_total} targets are met.
            {data.score.pending.length > 0 && ` ${data.score.pending.join(", ")} is measured live and not counted yet.`}
          </p>
          <ul className="mt-6 space-y-2.5">
            {data.score.by_area.map((area) => (
              <li key={area.area} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 text-sm">
                <span className="text-ink">{area.area}</span>
                <span className="tabular text-muted">{area.earned} / {area.available}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className={cx("p-5 lg:p-8", failing.length ? "bg-warn-soft" : "bg-success-soft")}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-ink">
              {failing.length
                ? `${failing.length} of ${data.checks.length} reported figures do not match the files`
                : "Reported figures match the files"}
            </h2>
            <Badge tone={failing.length ? "warn" : "success"}>{failing.length ? "Needs review" : "Consistent"}</Badge>
          </div>
          <p className="mt-1 text-sm text-ink">
            The evaluator re-runs numbers live. A figure counts only if it can be reproduced.
          </p>
          <ul className="mt-4 divide-y divide-line rounded-md bg-surface">
            {data.checks.map((check) => <CheckRow key={check.id} check={check} />)}
          </ul>
        </div>
      </Card>

      {missing.length > 0 && (
        <button
          onClick={onOpenPipeline}
          className="mt-4 flex w-full items-center justify-between gap-3 rounded-lg border border-line bg-surface px-5 py-3 text-left text-sm shadow-card hover:bg-surface-sunk"
        >
          <span className="text-ink">
            <strong className="font-semibold">{missing.length} required submission {missing.length === 1 ? "item is" : "items are"} missing:</strong>{" "}
            {missing.flatMap((r) => r.missing).join(", ")}
          </span>
          <span className="flex shrink-0 items-center gap-1 font-semibold text-accent">Checklist <ArrowRight aria-hidden className="size-4" /></span>
        </button>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <Card>
          <CardHeader
            title="Metric scorecard"
            hint={<>Bar: reported value. <span className="font-medium text-ink">Thin tick</span>: floor. <span className="font-semibold text-ink">Bold tick</span>: target.</>}
          />
          <div className="px-5 pb-5 lg:px-6">
            {areas.map((area) => (
              <div key={area} className="mt-5">
                <h3 className="text-sm font-semibold text-muted">{area}</h3>
                <ul className="mt-1 divide-y divide-line">
                  {headline.filter((m) => (m.area ?? "Other") === area).map((m) => <MetricRow key={m.id} metric={m} />)}
                </ul>
              </div>
            ))}
          </div>
        </Card>

        <div className="grid grid-cols-1 content-start gap-6">
          <Card>
            <CardHeader title="Field-level F1 by agent" hint="M3 on each agent's evaluation cases. Bold tick: 0.85 target." />
            <ul className="space-y-4 px-5 pb-5 pt-4 lg:px-6">
              {agents.map((agent) => (
                <li key={agent.name}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <span className="font-medium text-ink">{agentLabel(agent.name)}</span>
                    <span className="tabular text-muted"><span className="font-semibold text-ink">{agent.f1!.toFixed(3)}</span> on {agent.cases} cases</span>
                  </div>
                  <ScoreBar value={agent.f1!} target={0.85} label={agentLabel(agent.name)} />
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardHeader title="Corpus and runs" />
            <dl className="grid grid-cols-2 gap-x-4 gap-y-5 px-5 pb-5 pt-4 lg:px-6">
              <Stat label="Corpus files" value={data.corpus.files} sub={`${data.corpus.size_mb} MB in data/`} />
              <Stat label="Sources mapped" value={data.sources.length} sub={`${data.agents.filter((a) => a.has_code).length} agents with code`} />
              <Stat label="Logged inputs" value={data.automation.events} sub={`${data.automation.runs.length} runs, ${data.automation.live_failures} live failures`} />
              <Stat label="Automated" value={data.automation.rate === null ? "n/a" : pct(data.automation.rate)} sub={`${data.automation.with_fallback} automatic fallbacks`} />
              <Stat label="Latency per input" value={data.telemetry.latency_sec == null ? "n/a" : `${data.telemetry.latency_sec.toFixed(1)} s`} sub="End-to-end runs" />
              <Stat label="IMD districts" value={data.corpus.imd_districts} sub="District forecasts" />
            </dl>
          </Card>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader
          title="Adapter against base model"
          hint={`F1 on ${data.adapter.cases.length} held-out handbook pages, recomputed from eval/adapter_comparison.csv. ${data.adapter.adapter_model.split(" + ")[0]}.`}
          action={<AdapterTableToggle data={data} />}
        />
        <div className="grid grid-cols-1 gap-6 px-5 pb-5 pt-4 lg:grid-cols-[minmax(0,1fr)_14rem] lg:px-6">
          <AdapterChart cases={data.adapter.cases} />
          <dl className="grid grid-cols-3 gap-4 lg:grid-cols-1 lg:content-start">
            <Stat label="Adapter macro F1" value={data.adapter.macro.adapter_f1.toFixed(3)} />
            <Stat label="Base macro F1" value={data.adapter.macro.base_f1.toFixed(3)} />
            <Stat label="Cases improved" value={`${data.adapter.wins} of ${data.adapter.cases.length}`} sub={`${data.adapter.ties} tied at zero`} />
          </dl>
        </div>
      </Card>
    </>
  );
}

function CheckRow({ check }: { check: OverviewData["checks"][number] }) {
  return (
    <li className="grid grid-cols-[1.25rem_minmax(0,1fr)] gap-x-3 px-4 py-3 text-sm">
      <span className={cx("mt-0.5 flex size-5 items-center justify-center rounded-pill", check.ok ? "bg-success text-on-status" : "bg-warn text-on-status")}>
        {check.ok ? <Check aria-hidden className="size-3.5" /> : <X aria-hidden className="size-3.5" />}
      </span>
      <div className="min-w-0">
        <p className="font-medium text-ink">
          {check.label} <span className="sr-only">{check.ok ? "matches" : "does not match"}</span>
        </p>
        <p className="tabular mt-0.5 flex flex-wrap items-center gap-x-2 text-muted">
          <span>Reported <span className="font-semibold text-ink">{check.reported}</span></span>
          {check.ok ? <Equal aria-hidden className="size-3.5" /> : <span aria-hidden>≠</span>}
          <span>From files <span className="font-semibold text-ink">{check.recomputed}</span></span>
        </p>
        {!check.ok && <p className="mt-1 text-muted">{check.detail}</p>}
      </div>
    </li>
  );
}

function MetricRow({ metric }: { metric: Metric }) {
  const badge = statusBadge[metric.status ?? "met"];
  return (
    <li className="grid grid-cols-[2.5rem_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 py-2.5 sm:grid-cols-[2.5rem_minmax(0,11rem)_minmax(0,1fr)_4.5rem_auto]" title={metric.notes}>
      <span className="tabular text-sm font-semibold text-muted">{metric.id}</span>
      <span className="truncate text-sm text-ink">
        {metric.name.replace(/\s*\(.*\)/, "")}
        {metric.lower_is_better && <span className="text-muted"> (lower is better)</span>}
      </span>
      <span className="tabular justify-self-end text-sm font-semibold text-ink sm:order-4">{metricValue(metric.id, metric.value)}</span>
      <div className="col-span-2 sm:order-3 sm:col-span-1"><BulletBar metric={metric} /></div>
      <span className="justify-self-end sm:order-5"><Badge tone={badge.tone}>{badge.text}</Badge></span>
    </li>
  );
}

function AdapterTableToggle({ data }: { data: OverviewData }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)} className="min-h-11 text-sm font-semibold text-accent underline-offset-4 hover:underline">
        View as table
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-scrim p-0 sm:items-center sm:p-6" onClick={() => setOpen(false)}>
          <div role="dialog" aria-modal="true" aria-label="Adapter comparison table" onClick={(e) => e.stopPropagation()}
               className="max-h-[85dvh] w-full max-w-2xl animate-rise overflow-auto rounded-t-xl bg-surface p-5 shadow-raised sm:rounded-xl">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-lg font-semibold">Adapter comparison</h2>
              <button autoFocus onClick={() => setOpen(false)} className="min-h-11 px-2 text-sm font-semibold text-accent">Close</button>
            </div>
            <table className="tabular w-full text-left text-sm">
              <thead className="text-muted">
                <tr><th className="py-2 font-medium">Case</th><th className="font-medium">Source page</th><th className="text-right font-medium">Fields</th><th className="text-right font-medium">Base</th><th className="text-right font-medium">Adapter</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.adapter.cases.map((c) => (
                  <tr key={c.case_id}>
                    <td className="py-2">{c.case_id}</td><td>{c.pdf_file.split("/").pop()} p.{c.pdf_page}</td>
                    <td className="text-right">{c.ref_fields}</td><td className="text-right">{c.base_f1.toFixed(3)}</td><td className="text-right font-semibold">{c.adapter_f1.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
