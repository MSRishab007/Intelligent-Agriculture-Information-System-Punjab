import { Check, FileCode2, FileText, X } from "lucide-react";
import { Badge, Card, CardHeader, PageTitle } from "../components/ui";
import type { Overview } from "../lib/api";
import { agentLabel, cx, shortTime } from "../lib/format";

const sourceTone = { done: "success", partial: "warn", pending: "neutral" } as const;

export function Pipeline({ data }: { data: Overview }) {
  return (
    <>
      <PageTitle
        title="Pipeline"
        lead="Which agent owns each source, what the submission still needs, and what the orchestrator logged on its recent runs."
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Agents and their sources" hint="From docs/source_agent_map.csv, docs/agents and agents/." />
          <ul className="divide-y divide-line px-5 pb-3 pt-2 lg:px-6">
            {data.agents.map((agent) => (
              <li key={agent.name} className="py-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-sans text-base font-semibold tracking-normal text-ink">{agentLabel(agent.name)}</h3>
                  <div className="flex gap-2 text-xs text-muted">
                    <Presence ok={agent.has_code} icon={FileCode2} label="Code" />
                    <Presence ok={agent.has_card} icon={FileText} label="Card" />
                  </div>
                </div>
                <p className="mt-0.5 break-all text-xs text-muted">
                  agents/{agent.name}.py{agent.metrics_name && `, reported in metrics as ${agent.metrics_name}`}
                </p>
                {agent.sources.length > 0 ? (
                  <ul className="mt-2 flex flex-wrap gap-1.5">
                    {agent.sources.map((source) => {
                      const status = (data.sources.find((s) => s.source === source)?.status ?? "pending") as keyof typeof sourceTone;
                      return (
                        <li key={source} className="flex items-center gap-1.5 rounded-pill border border-line py-0.5 pl-2.5 pr-1 text-xs text-ink">
                          {source}<Badge tone={sourceTone[status] ?? "neutral"}>{status}</Badge>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="mt-2 text-sm text-muted">No inventory source is mapped to this agent.</p>
                )}
              </li>
            ))}
          </ul>
        </Card>

        <div className="grid grid-cols-1 content-start gap-6">
          <Card>
            <CardHeader title="Submission checklist" hint="The 11 items the TA checks before the session, plus the manifest." />
            <ul className="divide-y divide-line px-5 pb-3 pt-2 lg:px-6">
              {data.required.map((item) => (
                <li key={item.label} className="flex items-start gap-3 py-2.5 text-sm">
                  <span className={cx("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-pill text-on-status", item.present ? "bg-success" : "bg-danger")}>
                    {item.present ? <Check aria-hidden className="size-3.5" /> : <X aria-hidden className="size-3.5" />}
                  </span>
                  <div className="min-w-0">
                    <p className="font-medium text-ink">{item.label} <span className="sr-only">{item.present ? "present" : "missing"}</span></p>
                    <p className="break-all text-xs text-muted">
                      {item.present ? item.paths.join(", ") : <>Missing: <span className="font-semibold text-danger">{item.missing.join(", ")}</span></>}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          <Card>
            <CardHeader title="Work by agent" hint="Events, records written and time spent, summed over the automation log." />
            <div className="overflow-x-auto px-5 pb-5 pt-3 lg:px-6">
              <table className="tabular w-full min-w-[26rem] text-left text-sm">
                <thead className="text-muted">
                  <tr><th className="py-2 font-medium">Agent</th><th className="text-right font-medium">Events</th><th className="text-right font-medium">Records</th><th className="text-right font-medium">Time</th></tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.automation.by_agent.map((row) => (
                    <tr key={row.agent}>
                      <td className="py-2 text-ink">{agentLabel(row.agent)}</td>
                      <td className="text-right">{row.events}</td>
                      <td className="text-right">{row.records.toLocaleString()}</td>
                      <td className="text-right">{row.latency_sec.toLocaleString()} s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader title="Recent automation log" hint={`Latest ${data.automation.recent.length} of ${data.automation.events} rows in logs/automation_log.csv.`} />
        {/* Desktop: table. Phone: one stacked entry per row. */}
        <div className="hidden px-6 pb-5 pt-3 lg:block">
          <table className="w-full table-fixed text-left text-sm">
            <thead className="text-muted">
              <tr>
                <th className="w-32 py-2 font-medium">When</th><th className="w-44 font-medium">Agent</th><th className="font-medium">Input</th>
                <th className="w-32 font-medium">Status</th><th className="w-20 text-right font-medium">Records</th><th className="w-20 text-right font-medium">Time</th>
              </tr>
            </thead>
            <tbody className="tabular divide-y divide-line">
              {data.automation.recent.map((row, i) => (
                <tr key={i}>
                  <td className="py-2 text-muted">{shortTime(row.timestamp)}</td>
                  <td className="truncate text-ink">{agentLabel(row.agent)}</td>
                  <td className="truncate pr-4 text-muted" title={row.input_attempted}>{row.input_attempted}</td>
                  <td><LogStatus row={row} /></td>
                  <td className="text-right">{row.records_output}</td>
                  <td className="text-right">{Number(row.latency_sec).toFixed(1)} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="divide-y divide-line px-5 pb-3 pt-2 lg:hidden">
          {data.automation.recent.slice(0, 20).map((row, i) => (
            <li key={i} className="py-3 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-ink">{agentLabel(row.agent)}</span>
                <LogStatus row={row} />
              </div>
              <p className="mt-1 line-clamp-2 break-all text-muted">{row.input_attempted}</p>
              <p className="tabular mt-1 text-xs text-muted">{shortTime(row.timestamp)}, {row.records_output} records, {Number(row.latency_sec).toFixed(1)} s</p>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function Presence({ ok, icon: Icon, label }: { ok: boolean; icon: typeof Check; label: string }) {
  return (
    <span className={cx("flex items-center gap-1", ok ? "text-success" : "text-danger")}>
      <Icon aria-hidden className="size-3.5" />{label}{ok ? "" : " missing"}
    </span>
  );
}

function LogStatus({ row }: { row: Overview["automation"]["recent"][number] }) {
  const fallback = !row.fallback_or_manual_intervention.toUpperCase().startsWith("NONE");
  return (
    <span title={row.fallback_or_manual_intervention}>
      <Badge tone={fallback ? "warn" : "success"}>{fallback ? "Fallback" : row.status.toLowerCase().replace(/^./, (c) => c.toUpperCase())}</Badge>
    </span>
  );
}
