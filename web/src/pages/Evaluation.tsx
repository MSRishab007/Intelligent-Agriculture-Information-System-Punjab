import { useEffect, useState } from "react";
import { Card, Notice, Spinner } from "../components/ui";
import { getOverview, type Overview as OverviewData } from "../lib/api";
import { cx } from "../lib/format";
import { Overview } from "./Overview";
import { Pipeline } from "./Pipeline";

/** Project evaluation, kept apart from the public pages: measured metrics and pipeline logs. */
export function Evaluation() {
  const [tab, setTab] = useState<"metrics" | "pipeline">("metrics");
  const [data, setData] = useState<OverviewData | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { getOverview().then(setData).catch(() => setFailed(true)); }, []);

  return (
    <>
      <div role="tablist" aria-label="Evaluation view" className="mb-6 inline-flex rounded-md border border-line-strong bg-surface p-0.5">
        {(["metrics", "pipeline"] as const).map((id) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                  className={cx("min-h-10 rounded-sm px-4 text-sm font-medium", tab === id ? "bg-accent text-accent-ink" : "text-muted hover:text-ink")}>
            {id === "metrics" ? "Metrics" : "Pipeline"}
          </button>
        ))}
      </div>
      {failed && <Notice tone="danger" title="The evaluation files could not be read">Reload the page to try again.</Notice>}
      {!data && !failed && <Card className="p-8"><Spinner label="Reading evaluation files" /></Card>}
      {data && (tab === "metrics" ? <Overview data={data} onOpenPipeline={() => setTab("pipeline")} /> : <Pipeline data={data} />)}
    </>
  );
}
