// Typed client for server/app.py.

export interface Metric {
  id: string; name: string; scope: string; value: number; floor: number | null; target: number | null;
  n_cases: number; evidence: string; notes: string; area: string | null; lower_is_better: boolean;
  attainment: number | null; status: "met" | "partial" | "below" | null;
}
export interface Check { id: string; label: string; reported: string; recomputed: string; ok: boolean; detail: string }
export interface Agent {
  name: string; metrics_name?: string; f1?: number; cases?: number; provenance?: number; tool_selection?: number;
  tool_input?: number; groundedness?: number; has_card: boolean; has_code: boolean; sources: string[];
}
export interface AdapterCase { case_id: string; pdf_file: string; pdf_page: string; ref_fields: number; base_f1: number; adapter_f1: number }
export interface LogRow {
  timestamp: string; run_id: string; stage: string; agent: string; input_attempted: string; status: string;
  fallback_or_manual_intervention: string; records_output: string; latency_sec: string;
}
export interface Overview {
  project: { name: string; phase: string; state: string };
  score: {
    earned: number; available: number; targets_met: number; targets_total: number; pending: string[];
    by_area: { area: string; earned: number; available: number }[];
  };
  metrics: Metric[];
  agents: Agent[];
  adapter: {
    cases: AdapterCase[]; base_model: string; adapter_model: string;
    macro: { base_f1: number; adapter_f1: number; delta: number }; overlap_cases: number; wins: number; ties: number;
  };
  automation: {
    events: number; automated: number; with_fallback: number; rate: number | null; live_failures: number;
    by_status: Record<string, number>;
    by_agent: { agent: string; events: number; records: number; latency_sec: number }[];
    runs: { run_id: string; started: string; ended: string; events: number; latency_sec: number; records: number; failed: number }[];
    recent: LogRow[];
  };
  sources: { source: string; agent: string; status: string }[];
  corpus: {
    files: number; size_mb: number; by_type: Record<string, number>; manifest_rows: number; punjabi_pdfs: number;
    translated_txt: number; imd_districts: number; eval_cases: number;
  };
  checks: Check[];
  required: { label: string; paths: string[]; missing: string[]; present: boolean }[];
  telemetry: { latency_sec: number | null; tokens: number | null; retries: number | null };
}
export interface Health {
  engine: "lite" | "pipeline";
  index: { ready: boolean; error: string | null; passages: number; build_sec: number; by_group: Record<string, number> };
  ocr: { tesseract: boolean; languages: string[]; ready: boolean };
  llm?: { backend: "local" | "openai" | "off"; model: string | null; loaded: boolean; error: string | null };
}
export interface Source { n: number; source: string; agent: string; group: string; locator: string; score: number; excerpt: string }
export interface OcrPage { page: number; strategy: string; reason: string; gurmukhi_chars: number; latency_sec: number; text?: string; truncated?: boolean }
export interface VocabEntry { term: string; roman: string; english: string | null; category: string | null; count: number; pages: number[]; locator: string }
export interface OcrResult {
  run_id: string; source: string; status: string; pages: OcrPage[]; strategies: Record<string, number>;
  vocabulary: VocabEntry[]; vocabulary_total: number; trace_log: string[]; elapsed_sec: number;
  summary: {
    tokens: number; content_tokens: number; unique_terms: number; glossed_terms: number; unglossed_terms: number;
    glossary_token_coverage: number; by_category: Record<string, number>;
  };
}
export interface OcrSamples { samples: { name: string; pages: number; size_mb: number }[]; ocr: Health["ocr"]; max_pages: number }

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return response.json() as Promise<T>;
}

export const getOverview = () => getJson<Overview>("/api/overview");
export const getHealth = () => getJson<Health>("/api/health");
export const getOcrSamples = () => getJson<OcrSamples>("/api/ocr/samples");
export const previewUrl = (sample: string, page: number) =>
  `/api/ocr/preview?sample=${encodeURIComponent(sample)}&page=${page}`;

/** POST a request and read the Server-Sent Events response, calling `onEvent` for each event. */
export async function streamEvents(
  path: string,
  init: RequestInit,
  onEvent: (event: string, data: any) => void,
): Promise<void> {
  const response = await fetch(path, { method: "POST", ...init });
  if (!response.ok || !response.body) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch { /* keep the generic message */ }
    throw new Error(detail);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary: number;
    while ((boundary = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trim());
      }
      if (data.length) onEvent(event, JSON.parse(data.join("\n")));
    }
  }
}

// ---- Public Punjab statistics -------------------------------------------------
export interface District { lgd: number; name: string; short: string; abbr: string; has_data: boolean; col: number; row: number }
export interface PunjabMeta {
  districts: District[]; first_year: number; last_year: number; latest_year: number; crops: string[]; price_date: string;
  forecast_dates: string[];
  sources: { name: string; covers: string; url: string }[];
}
export interface Kpi { id: string; label: string; value: number | null; unit: string; change_pct: number | null; year: number; lower_is_better?: boolean; compare?: string; change_unit?: string }
export interface CropRow { crop: string; area_ha: number; production_t: number | null; yield_kg_ha: number | null }
export interface SeriesPoint { year: number; source?: string; area_ha: number; production_t: number | null; yield_kg_ha: number | null }
export interface PriceRow { commodity: string; market: string; district: string; date: string; modal: number | null; min: number | null; max: number | null }
export type MapMeasure = "wheat_yield" | "rice_yield" | "cropped_area" | "groundwater" | "wells_falling" | "soil_oc";
export interface SoilCard {
  lgd?: number; district: string; year: string; districts?: number; ph: number; organic_carbon_pct: number;
  nitrogen: string; phosphorus: string; potassium: string; zinc: string;
}
export interface PunjabOverview {
  selection: { lgd: number; name: string; is_state: boolean };
  year: number; compare_year: number; kpis: Kpi[]; crop_mix: CropRow[];
  series: { crop: string; points: SeriesPoint[] };
  groundwater: { year: number; depth_m: number; districts: number }[];
  prices: PriceRow[];
  map: Record<MapMeasure, Record<string, number>> | null;
  weather: { date: string; districts: number; tmax?: number; tmin?: number; rain_mm?: number; humidity?: number }[];
  soil: SoilCard | null;
  soil_districts: SoilCard[];
  extraction: { year: string; percent: number; source: string; url: string }[];
  wells: { year: string; falling_pct: number; rising_pct: number; wells: string; url: string } | null;
}
export interface Recommendations {
  varieties: { crop: string; variety: string; yield_kg_ha: number; season: string; page: string }[];
  msp: { crop: string; grade: string; season: string; price: number }[];
}
export const getPunjabMeta = () => getJson<PunjabMeta>("/api/punjab/meta");
export const getPunjabOverview = (district: number | null, crop: string) =>
  getJson<PunjabOverview>(`/api/punjab/overview?crop=${encodeURIComponent(crop)}${district ? `&district=${district}` : ""}`);
export const getRecommendations = () => getJson<Recommendations>("/api/punjab/recommendations");

// ---- Visitor uploads ------------------------------------------------------------
export interface UploadColumn {
  name: string; type: "number" | "text"; filled: number; distinct: number;
  min?: number; max?: number; mean?: number; sum?: number; examples?: string[];
}
export interface UploadTable {
  label: string; rows: number; columns: UploadColumn[]; header: string[]; preview: (string | number)[][];
  district_column: string | null; districts_matched: number;
  by_district: Record<string, { district: string; sum: number; mean: number; rows: number }[]>;
}
export interface UploadResult {
  id: string; name: string; size: number; kind: "table" | "document" | "image" | "text" | "punjabi_document" | "unknown";
  detected: string | null; notes: string[]; table: UploadTable | null;
  text: { how: string; characters: number; words: number; language: string; preview: string } | null;
  ocr: OcrResult | null; searchable_passages: number; saved: boolean; sample: string | null;
}
export const getUpload = (id: string) => getJson<UploadResult>(`/api/upload/${id}`);
export async function deleteUpload(id: string): Promise<void> {
  await fetch(`/api/upload/${id}`, { method: "DELETE" });
}
export async function uploadFile(input: { file?: File; sample?: string; pages?: string }): Promise<UploadResult> {
  const form = new FormData();
  if (input.file) form.append("file", input.file);
  if (input.sample) form.append("sample", input.sample);
  if (input.pages) form.append("pages", input.pages);
  const response = await fetch("/api/upload", { method: "POST", body: form });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Upload failed (${response.status})`);
  return body as UploadResult;
}
