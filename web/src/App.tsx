import { useCallback, useEffect, useState } from "react";
import { Shell, TITLES, type View, VIEWS } from "./components/Shell";
import { Card, Notice, Spinner } from "./components/ui";
import { deleteUpload, getHealth, getPunjabMeta, getUpload, type Health, type PunjabMeta, type UploadResult } from "./lib/api";
import { Ask } from "./pages/Ask";
import { Evaluation } from "./pages/Evaluation";
import { Punjab } from "./pages/Punjab";
import { Upload } from "./pages/Upload";

const UPLOADS_KEY = "agriagent.uploads";

function savedIds(): string[] {
  try {
    const ids = JSON.parse(window.localStorage.getItem(UPLOADS_KEY) ?? "[]");
    return Array.isArray(ids) ? ids.filter((id) => typeof id === "string").slice(-20) : [];
  } catch {
    return [];  // storage unavailable or corrupt: start with no remembered uploads
  }
}

function rememberIds(ids: string[]): void {
  try { window.localStorage.setItem(UPLOADS_KEY, JSON.stringify(ids)); } catch { /* storage unavailable */ }
}

function readHash(): { view: View; district: number | null } {
  const [path, query = ""] = window.location.hash.replace(/^#\/?/, "").split("?");
  const district = Number(new URLSearchParams(query).get("district"));
  return { view: VIEWS.includes(path as View) ? (path as View) : "punjab", district: district || null };
}

export default function App() {
  const [{ view, district }, setRoute] = useState(readHash);
  const [meta, setMeta] = useState<PunjabMeta | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [uploads, setUploads] = useState<UploadResult[]>([]);
  const [failed, setFailed] = useState(false);
  const [restored, setRestored] = useState(false);

  // The address carries the section and the district, so a filtered view can be shared as a link.
  const go = useCallback((next: View, nextDistrict: number | null, scroll = true) => {
    window.location.hash = `/${next}${nextDistrict ? `?district=${nextDistrict}` : ""}`;
    if (scroll) window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    getPunjabMeta().then(setMeta).catch(() => setFailed(true));
    let timer: number | undefined;
    const poll = () => getHealth().then((h) => {
      setHealth(h);
      if (!h.index.ready) timer = window.setTimeout(poll, 1500);
    }).catch(() => setHealth(null));
    poll();
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const name = meta?.districts.find((d) => d.lgd === district)?.name;
    document.title = `${view === "punjab" && name ? `${name} district` : TITLES[view]} | AgriAgent Punjab`;
  }, [view, district, meta]);

  // Uploads live on the server; this browser remembers their ids so they are still here on the next visit.
  useEffect(() => {
    Promise.all(savedIds().map((id) => getUpload(id).catch(() => null))).then((found) => {
      setUploads((all) => [...found.filter((u): u is UploadResult => u !== null), ...all]);
      setRestored(true);
    });
  }, []);
  useEffect(() => { if (restored) rememberIds(uploads.map((u) => u.id)); }, [uploads, restored]);

  const removeUpload = (id: string) => {
    setUploads((all) => all.filter((u) => u.id !== id));
    deleteUpload(id).catch(() => undefined);
  };

  return (
    <Shell view={view} onNavigate={(next) => go(next, district)} meta={meta}>
      {failed && (
        <Notice tone="danger" title="The site could not reach its data service">
          Reload the page in a moment. If you run this site yourself, start it with <code className="font-semibold">python dashboard.py</code>.
        </Notice>
      )}
      {!meta && !failed && <Card className="p-8"><Spinner label="Loading Punjab" /></Card>}
      {meta && view === "punjab" && (
        <Punjab meta={meta} district={district} onDistrict={(lgd) => go("punjab", lgd, false)} onAsk={() => go("ask", district)} />
      )}
      {/* Ask and Your data stay mounted so an answer in progress or an upload survives a tab switch */}
      {meta && (
        <div hidden={view !== "ask"}>
          <Ask health={health} districts={meta.districts} district={district} onDistrict={(lgd) => go("ask", lgd, false)}
               uploads={uploads} onRemoveUpload={removeUpload} />
        </div>
      )}
      <div hidden={view !== "data"}>
        <Upload uploads={uploads} onAdd={(result) => setUploads((all) => [...all, result])} onRemove={removeUpload} onAsk={() => go("ask", district)} />
      </div>
      {view === "evaluation" && <Evaluation />}
    </Shell>
  );
}
