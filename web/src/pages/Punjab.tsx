import { ArrowDownRight, ArrowUpRight, BookOpenCheck, CloudRain, CloudSun, Droplets, LandPlot, Map as MapIcon, MapPin, MessageSquareText, Mountain, Search, Sprout, Store, TrendingUp, Wheat, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { RankBars, TrendChart } from "../components/charts";
import { Card, CardHeader, Notice, Spinner, TopicIcon } from "../components/ui";
import { cropTone, LAND_CHIP, RAMPS, SOIL_CHIP, WATER, WEATHER_CHIP } from "../lib/colors";
import {
  type District, getPunjabOverview, getRecommendations, type Kpi, type MapMeasure, type PunjabMeta,
  type PunjabOverview, type Recommendations, type SeriesPoint,
} from "../lib/api";
import { cx, indian } from "../lib/format";

const MEASURES: { id: MapMeasure; label: string; unit: string; format: (v: number) => string }[] = [
  { id: "wheat_yield", label: "Wheat yield", unit: "kg per hectare", format: (v) => v.toLocaleString("en-IN") },
  { id: "rice_yield", label: "Rice yield", unit: "kg per hectare", format: (v) => v.toLocaleString("en-IN") },
  { id: "cropped_area", label: "Cropped area", unit: "hectares", format: indian },
  { id: "groundwater", label: "Groundwater depth", unit: "metres below ground", format: (v) => v.toFixed(1) },
];
const TREND: { id: keyof SeriesPoint; label: string; unit: string }[] = [
  { id: "production_t", label: "Production", unit: "tonnes" },
  { id: "area_ha", label: "Area", unit: "hectares" },
  { id: "yield_kg_ha", label: "Yield", unit: "kg per hectare" },
];
const KPI_STYLE: Record<string, { icon: typeof Wheat; chip: string; bar: string }> = {
  area: { icon: LandPlot, chip: LAND_CHIP, bar: "bg-land" },
  wheat_production: { icon: Wheat, chip: cropTone("Wheat").chip, bar: cropTone("Wheat").bar },
  wheat_yield: { icon: Wheat, chip: cropTone("Wheat").chip, bar: cropTone("Wheat").bar },
  rice_production: { icon: Sprout, chip: cropTone("Rice (Paddy)").chip, bar: cropTone("Rice (Paddy)").bar },
  rice_yield: { icon: Sprout, chip: cropTone("Rice (Paddy)").chip, bar: cropTone("Rice (Paddy)").bar },
  groundwater: { icon: Droplets, chip: WATER.chip, bar: WATER.bar },
};

export function Punjab({ meta, district, onDistrict, onAsk }: {
  meta: PunjabMeta; district: number | null; onDistrict: (lgd: number | null) => void; onAsk: () => void;
}) {
  const [crop, setCrop] = useState("Wheat");
  const [data, setData] = useState<PunjabOverview | null>(null);
  const [state, setState] = useState<PunjabOverview | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    setFailed(false);
    getPunjabOverview(district, crop).then((d) => live && setData(d)).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, [district, crop]);
  useEffect(() => { getPunjabOverview(null, "Wheat").then(setState).catch(() => undefined); }, []);

  const selected = meta.districts.find((d) => d.lgd === district) ?? null;
  const place = selected ? `${selected.name} district` : "Punjab";

  return (
    <>
      <section className="overflow-hidden rounded-xl bg-hero text-hero-ink shadow-raised">
        <div className="p-6 lg:p-10">
          <p className="text-sm font-medium text-hero-muted">
            {selected ? "District profile" : `${meta.districts.length} districts, ${meta.first_year} to ${meta.last_year}`}
          </p>
          <h1 className="mt-2 max-w-[18ch] text-3xl font-semibold lg:text-4xl">
            {selected ? selected.name : "Farming in Punjab, district by district"}
          </h1>
          <p className="mt-3 max-w-[60ch] text-hero-muted lg:text-lg">
            {selected
              ? `What ${selected.name} grows, how much it harvests, its weather, its soil and how its groundwater has moved.`
              : "What the state grows, how much it harvests, what crops fetch in the mandi and how deep the water table has fallen. Pick a district to see its own numbers."}
          </p>
          <DistrictPicker districts={meta.districts} value={district} onChange={onDistrict} />
        </div>
        {data && data.crop_mix.length > 0 && <FieldStrip data={data} place={selected ? selected.name : "Punjab"} onCrop={setCrop} />}
      </section>

      {failed && <div className="mt-6"><Notice tone="danger" title="The figures could not be loaded">Check your connection and reload the page.</Notice></div>}
      {!data && !failed && <Card className="mt-6 p-8"><Spinner label={`Loading figures for ${place}`} /></Card>}

      {data && (
        <div className={cx("transition-opacity duration-(--dur-base)", data.selection.lgd !== (district ?? 3) && "opacity-60")}>
          <dl className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            {data.kpis.map((kpi) => <KpiTile key={kpi.id} kpi={kpi} compareYear={kpi.year - 10} />)}
          </dl>

          <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            {state?.map && <TileMap meta={meta} map={state.map} year={state.year} district={district} onDistrict={onDistrict} />}
            <Card>
              <CardHeader icon={<TopicIcon icon={LandPlot} tone={LAND_CHIP} />} title={`What ${selected ? selected.name : "Punjab"} grows`} hint={`Area under each crop in ${data.year}. Select a crop to see its history.`} />
              <div className="px-5 pb-5 pt-4 lg:px-6">
                {data.crop_mix.length
                  ? <RankBars rows={data.crop_mix.slice(0, 8).map((r) => ({ label: r.crop, value: r.area_ha, note: "ha", bar: cropTone(r.crop).bar }))}
                              format={indian} selected={crop} onSelect={setCrop} />
                  : <p className="text-sm text-muted">No crop records for this district. It was formed after the series began.</p>}
              </div>
            </Card>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <TrendCard data={data} crops={meta.crops} crop={crop} onCrop={setCrop} place={place} />
            <Card>
              <CardHeader icon={<TopicIcon icon={Droplets} tone={WATER.chip} />} title="Depth to groundwater" hint={`Before the monsoon, in dug wells${selected ? "" : ", averaged over reporting districts"}. A rising line means the water table is falling.`} />
              <div className="px-5 pb-5 pt-4 lg:px-6">
                {data.groundwater.length > 1
                  ? <TrendChart compact tone={WATER} points={data.groundwater.map((g) => ({ year: g.year, value: g.depth_m }))} unit="metres" label={`Depth to groundwater in ${place}`} format={(v) => v.toFixed(1)} />
                  : <p className="py-10 text-sm text-muted">No groundwater observations are recorded for {place}.</p>}
              </div>
            </Card>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
            <Weather data={data} place={place} />
            <Soil data={data} place={place} />
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
            <Prices data={data} date={meta.price_date} place={place} />
            <Varieties crop={crop} />
          </div>

          <button onClick={onAsk}
                  className="mt-6 flex w-full items-center justify-between gap-4 rounded-lg bg-accent px-5 py-4 text-left text-accent-ink transition-colors duration-(--dur-fast) hover:bg-accent-strong lg:px-6">
            <span>
              <span className="block font-display text-lg font-semibold">Have a question about {selected ? selected.name : "farming in Punjab"}?</span>
              <span className="block text-sm">Ask it in plain words. Answers quote the handbooks and records, with the source beside each line.</span>
            </span>
            <MessageSquareText aria-hidden className="size-6 shrink-0" />
          </button>
        </div>
      )}
    </>
  );
}

function DistrictPicker({ districts, value, onChange }: { districts: District[]; value: number | null; onChange: (lgd: number | null) => void }) {
  return (
    <div className="mt-6 flex flex-wrap items-center gap-2">
      <label htmlFor="district" className="sr-only">Choose a district</label>
      <div className="relative">
        <MapPin aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-accent" />
        <select id="district" value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
                className="min-h-12 min-w-64 appearance-none rounded-md border border-surface bg-surface py-2 pl-9 pr-8 font-medium text-ink outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-hero-ink">
          <option value="">All of Punjab</option>
          {districts.map((d) => <option key={d.lgd} value={d.lgd}>{d.name}{d.has_data ? "" : " (no crop records)"}</option>)}
        </select>
      </div>
      {value && (
        <button onClick={() => onChange(null)} className="flex min-h-12 items-center gap-1.5 rounded-md border border-hero-line px-3 text-sm font-semibold text-hero-ink hover:bg-hero-line">
          <X aria-hidden className="size-4" />Back to all of Punjab
        </button>
      )}
    </div>
  );
}

function KpiTile({ kpi, compareYear }: { kpi: Kpi; compareYear: number }) {
  const up = (kpi.change_pct ?? 0) > 0;
  const worse = kpi.lower_is_better && up;
  const Arrow = up ? ArrowUpRight : ArrowDownRight;
  const style = KPI_STYLE[kpi.id] ?? KPI_STYLE.area;
  return (
    <div className="relative overflow-hidden rounded-lg border border-line bg-surface p-4 pt-5 shadow-card">
      <span aria-hidden className={cx("absolute inset-x-0 top-0 h-1", style.bar)} />
      <dt className="flex items-center gap-2 text-sm text-muted">
        <span className={cx("flex size-7 shrink-0 items-center justify-center rounded-sm", style.chip)}><style.icon aria-hidden className="size-4" /></span>
        {kpi.label}
      </dt>
      <dd className="tabular mt-3 font-display text-2xl font-semibold text-ink">
        {kpi.value === null ? "n/a" : kpi.unit === "m" ? kpi.value.toFixed(1) : indian(kpi.value)}
      </dd>
      <dd className="text-sm text-muted">{kpi.unit === "m" ? "metres" : kpi.unit === "ha" ? "hectares" : kpi.unit}</dd>
      <dd className={cx("tabular mt-2 flex items-center gap-1 text-xs", worse ? "font-medium text-warn" : "text-muted")}>
        {kpi.change_pct === null
          ? `${kpi.year}`
          : <><Arrow aria-hidden className="size-3.5" />{Math.abs(kpi.change_pct)}% {up ? (kpi.lower_is_better ? "deeper" : "more") : (kpi.lower_is_better ? "shallower" : "less")} than {compareYear}</>}
      </dd>
    </div>
  );
}

/** The hero's lower edge: the share of cropped land under each crop, in that crop's colour. */
function FieldStrip({ data, place, onCrop }: { data: PunjabOverview; place: string; onCrop: (crop: string) => void }) {
  const total = data.crop_mix.reduce((sum, r) => sum + r.area_ha, 0);
  const main = data.crop_mix.filter((r) => r.area_ha / total >= 0.004).slice(0, 6);
  const rest = total - main.reduce((sum, r) => sum + r.area_ha, 0);
  const share = (ha: number) => `${((ha / total) * 100).toFixed(ha / total < 0.1 ? 1 : 0)}%`;
  return (
    <div className="border-t border-hero-line px-6 pb-6 pt-5 lg:px-10">
      <p className="text-sm text-hero-muted">How {place}'s cropped land was shared out in {data.year}</p>
      <div className="mt-3 flex h-4 gap-0.5 overflow-hidden rounded-pill" role="img"
           aria-label={main.map((r) => `${r.crop} ${share(r.area_ha)}`).join(", ")}>
        {main.map((r) => <span key={r.crop} className={cx("h-full origin-left animate-grow", cropTone(r.crop).bar)} style={{ flexGrow: r.area_ha, minWidth: "0.375rem" }} />)}
        {rest > 0 && <span className="h-full bg-crop-other" style={{ flexGrow: rest, minWidth: "0.25rem" }} />}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
        {main.map((r) => (
          <li key={r.crop}>
            <button onClick={() => onCrop(r.crop)} className="flex min-h-8 items-center gap-2 rounded-sm text-hero-ink hover:underline">
              <span aria-hidden className={cx("size-2.5 rounded-pill ring-1 ring-hero-ink", cropTone(r.crop).bar)} />
              {r.crop} <span className="tabular text-hero-muted">{share(r.area_ha)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TileMap({ meta, map, year, district, onDistrict }: {
  meta: PunjabMeta; map: NonNullable<PunjabOverview["map"]>; year: number; district: number | null; onDistrict: (lgd: number | null) => void;
}) {
  const [measure, setMeasure] = useState<MapMeasure>("wheat_yield");
  const spec = MEASURES.find((m) => m.id === measure)!;
  const values = map[measure];
  const sorted = Object.values(values).sort((a, b) => a - b);
  const step = (v: number) => Math.min(4, Math.floor((sorted.filter((x) => x < v).length / Math.max(sorted.length, 1)) * 5));
  const columns = Math.max(...meta.districts.map((d) => d.col)) + 1;
  return (
    <Card>
      <CardHeader icon={<TopicIcon icon={MapIcon} tone={WATER.chip} />} title="Compare districts" hint="Each tile is a district, placed roughly where it lies. Select one to open its profile." />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        <div role="group" aria-label="Measure shown on the map" className="flex flex-wrap gap-1.5">
          {MEASURES.map((m) => (
            <button key={m.id} aria-pressed={measure === m.id} onClick={() => setMeasure(m.id)}
                    className={cx("flex min-h-10 items-center gap-2 rounded-pill border px-3 text-sm font-medium transition-colors duration-(--dur-fast)",
                      measure === m.id ? "border-ink bg-ink text-accent-ink" : "border-line-strong text-ink hover:bg-surface-sunk")}>
              <span aria-hidden className={cx("size-2.5 rounded-pill", RAMPS[m.id].swatch[3])} />{m.label}
            </button>
          ))}
        </div>
        <ul className="mt-4 grid gap-1.5" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
          {meta.districts.map((d) => {
            const value = values[String(d.lgd)];
            const has = value !== undefined;
            return (
              <li key={d.lgd} style={{ gridColumn: d.col + 1, gridRow: d.row + 1 }}>
                <button onClick={() => onDistrict(district === d.lgd ? null : d.lgd)} aria-pressed={district === d.lgd}
                        aria-label={`${d.name}: ${has ? `${spec.format(value)} ${spec.unit}` : "no data"}`} title={d.name}
                        className={cx("flex aspect-square w-full flex-col items-center justify-center rounded-md p-0.5 text-center transition-transform duration-(--dur-fast) ease-spring hover:scale-105",
                          has ? RAMPS[measure].steps[step(value)] : "bg-ramp-none text-muted",
                          district === d.lgd && "ring-2 ring-ink ring-offset-2 ring-offset-surface")}>
                  <span className="text-xs font-semibold sm:hidden">{d.abbr}</span>
                  <span className="hidden max-w-full truncate px-1 text-xs font-semibold sm:block">{d.short}</span>
                  <span className="tabular text-xs">{has ? (measure === "cropped_area" ? `${Math.round(value / 1000)}k` : spec.format(value)) : "n/a"}</span>
                </button>
              </li>
            );
          })}
        </ul>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
          <span>{spec.label}, {spec.unit}{measure === "groundwater" ? ", latest year reported" : `, ${year}`}</span>
          <span className="flex items-center gap-1.5">
            {sorted.length ? spec.format(sorted[0]) : ""}
            <span className="flex" aria-hidden>{RAMPS[measure].swatch.map((c) => <span key={c} className={cx("h-2.5 w-6 first:rounded-l-pill last:rounded-r-pill", c)} />)}</span>
            {sorted.length ? spec.format(sorted[sorted.length - 1]) : ""}
          </span>
        </div>
      </div>
    </Card>
  );
}

function TrendCard({ data, crops, crop, onCrop, place }: { data: PunjabOverview; crops: string[]; crop: string; onCrop: (c: string) => void; place: string }) {
  const [measure, setMeasure] = useState<keyof SeriesPoint>("production_t");
  const spec = TREND.find((t) => t.id === measure)!;
  const points = data.series.points.map((p) => ({ year: p.year, value: p[measure] as number | null }));
  const empty = points.every((p) => !p.value);
  return (
    <Card>
      <CardHeader
        icon={<TopicIcon icon={TrendingUp} tone={cropTone(data.series.crop).chip} />}
        title={`${data.series.crop} over time`}
        hint={`${spec.label} in ${place}, by year.`}
        action={
          <div>
            <label htmlFor="crop" className="sr-only">Crop</label>
            <select id="crop" value={crop} onChange={(e) => onCrop(e.target.value)}
                    className="min-h-11 rounded-md border border-line-strong bg-surface px-3 text-sm font-medium text-ink outline-none focus:border-accent">
              {crops.map((c) => <option key={c}>{c}</option>)}
            </select>
          </div>
        }
      />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        <div role="group" aria-label="Measure" className="mb-4 inline-flex rounded-md border border-line-strong p-0.5">
          {TREND.map((t) => (
            <button key={t.id} aria-pressed={measure === t.id} onClick={() => setMeasure(t.id)}
                    className={cx("min-h-10 rounded-sm px-3 text-sm font-medium", measure === t.id ? "bg-ink text-accent-ink" : "text-muted hover:text-ink")}>
              {t.label}
            </button>
          ))}
        </div>
        {empty
          ? <p className="py-10 text-sm text-muted">
              {data.series.crop === "Cotton" && measure !== "area_ha"
                ? "The source reports cotton output in bales, so tonnage and yield are not shown. Area is available."
                : `No ${spec.label.toLowerCase()} figures for ${data.series.crop} in ${place}.`}
            </p>
          : <TrendChart tone={cropTone(data.series.crop)} points={points} unit={spec.unit} label={`${data.series.crop} ${spec.label.toLowerCase()} in ${place}`} format={measure === "yield_kg_ha" ? (v) => v.toLocaleString("en-IN") : indian} />}
      </div>
    </Card>
  );
}

function Prices({ data, date, place }: { data: PunjabOverview; date: string; place: string }) {
  const [search, setSearch] = useState("");
  // One line per commodity: the middle modal price across the markets that reported it.
  const groups = useMemo(() => {
    const byCommodity = new Map<string, PunjabOverview["prices"]>();
    for (const p of data.prices) byCommodity.set(p.commodity, [...(byCommodity.get(p.commodity) ?? []), p]);
    return [...byCommodity.entries()].map(([commodity, rows]) => {
      const modal = rows.map((r) => r.modal ?? 0).sort((a, b) => a - b);
      return {
        commodity, markets: rows.length, modal: modal[Math.floor(modal.length / 2)],
        low: Math.min(...rows.map((r) => r.min ?? r.modal ?? 0)), high: Math.max(...rows.map((r) => r.max ?? r.modal ?? 0)),
        where: rows.length === 1 ? `${rows[0].market}, ${rows[0].district}` : `${rows.length} markets`,
      };
    }).sort((a, b) => b.markets - a.markets || a.commodity.localeCompare(b.commodity));
  }, [data.prices]);
  const needle = search.trim().toLowerCase();
  const rows = groups.filter((g) => !needle || g.commodity.toLowerCase().includes(needle));
  const shown = rows.slice(0, 10);
  const when = new Date(date).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
  return (
    <Card>
      <CardHeader icon={<TopicIcon icon={Store} tone={cropTone("Cotton").chip} />} title="Mandi prices" hint={`Price per quintal in ${place} markets as recorded on ${when}. This is a single day's record, not a live feed.`} />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        {groups.length === 0
          ? <p className="py-6 text-sm text-muted">No market in {place} reported prices on that day.</p>
          : <>
              <div className="relative">
                <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
                <label htmlFor="price-search" className="sr-only">Search a commodity</label>
                <input id="price-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search a crop, fruit or vegetable"
                       className="min-h-11 w-full rounded-md border border-line-strong bg-surface pl-9 pr-3 text-sm text-ink outline-none focus:border-accent" />
              </div>
              <ul className="mt-3 divide-y divide-line">
                {shown.map((g) => (
                  <li key={g.commodity} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-2.5 text-sm">
                    <span className="truncate font-medium text-ink">{g.commodity}</span>
                    <span className="tabular font-semibold text-ink">₹{g.modal.toLocaleString("en-IN")}</span>
                    <span className="truncate text-xs text-muted">{g.where}</span>
                    <span className="tabular text-right text-xs text-muted">₹{g.low.toLocaleString("en-IN")} to ₹{g.high.toLocaleString("en-IN")}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-muted" aria-live="polite">
                {rows.length === 0 ? "Nothing matches that search." : rows.length > shown.length ? `Showing ${shown.length} of ${rows.length} commodities. Search to find another.` : `${rows.length} commodities.`}
              </p>
            </>}
      </div>
    </Card>
  );
}

const dayLabel = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });

function Weather({ data, place }: { data: PunjabOverview; place: string }) {
  const days = data.weather;
  const year = days[0] ? new Date(days[0].date).getFullYear() : "";
  return (
    <Card>
      <CardHeader
        icon={<TopicIcon icon={CloudSun} tone={WEATHER_CHIP} />}
        title="Weather forecast"
        hint={days.length
          ? `IMD Agromet forecast for ${place}${data.selection.is_state ? `, averaged over ${days[0].districts} districts` : ""}, ${year}. From the saved bulletin, not a live feed.`
          : undefined}
      />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        {days.length === 0
          ? <p className="py-6 text-sm text-muted">No forecast is on file for {place}.</p>
          : <ul className="grid grid-cols-3 gap-2">
              {days.map((day) => (
                <li key={day.date} className="rounded-md bg-weather-soft p-3">
                  <p className="text-sm font-medium text-ink">{dayLabel(day.date)}</p>
                  <p className="tabular mt-2 font-display text-2xl font-semibold text-ink">
                    {day.tmax?.toFixed(0) ?? "n/a"}°<span className="text-base font-normal text-ink"> / {day.tmin?.toFixed(0) ?? "n/a"}°</span>
                  </p>
                  <p className="tabular mt-2 flex items-center gap-1.5 text-xs text-ink"><CloudRain aria-hidden className="size-3.5 text-accent" />{day.rain_mm ?? 0} mm rain</p>
                  <p className="tabular mt-1 flex items-center gap-1.5 text-xs text-ink"><Droplets aria-hidden className="size-3.5 text-accent" />{day.humidity?.toFixed(0) ?? "n/a"}% humidity</p>
                </li>
              ))}
            </ul>}
        {days.length > 0 && <p className="mt-3 text-xs text-muted">Highest and lowest temperature in °C, rainfall and morning relative humidity.</p>}
      </div>
    </Card>
  );
}

function Soil({ data, place }: { data: PunjabOverview; place: string }) {
  const soil = data.soil;
  const nutrients = soil ? [["Nitrogen", soil.nitrogen], ["Phosphorus", soil.phosphorus], ["Potassium", soil.potassium], ["Zinc", soil.zinc]] : [];
  return (
    <Card>
      <CardHeader
        icon={<TopicIcon icon={Mountain} tone={SOIL_CHIP} />}
        title="Soil health"
        hint={soil ? `Soil Health Card summary for ${place}, ${soil.year}${soil.districts ? `: averages and most common status across ${soil.districts} districts` : ""}.` : undefined}
      />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        {!soil
          ? <p className="py-6 text-sm text-muted">No Soil Health Card summary is on file for {place}.</p>
          : <>
              <dl className="grid grid-cols-2 gap-3">
                <div className="rounded-md bg-soil-soft p-3">
                  <dt className="text-sm text-ink">Soil pH</dt>
                  <dd className="tabular mt-1 font-display text-2xl font-semibold text-ink">{soil.ph}</dd>
                  <dd className="text-xs text-ink">{soil.ph > 7.3 ? "Alkaline" : soil.ph < 6.5 ? "Acidic" : "Neutral"}</dd>
                </div>
                <div className="rounded-md bg-soil-soft p-3">
                  <dt className="text-sm text-ink">Organic carbon</dt>
                  <dd className="tabular mt-1 font-display text-2xl font-semibold text-ink">{soil.organic_carbon_pct}%</dd>
                  <dd className="text-xs text-ink">{soil.organic_carbon_pct < 0.5 ? "Low" : soil.organic_carbon_pct <= 0.75 ? "Medium" : "High"}</dd>
                </div>
              </dl>
              <ul className="mt-3 divide-y divide-line">
                {nutrients.map(([name, status]) => (
                  <li key={name} className="flex items-baseline justify-between gap-3 py-2 text-sm">
                    <span className="font-medium text-ink">{name}</span><span className="text-right text-muted">{status}</span>
                  </li>
                ))}
              </ul>
            </>}
      </div>
    </Card>
  );
}

function Varieties({ crop }: { crop: string }) {
  const [data, setData] = useState<Recommendations | null>(null);
  useEffect(() => { getRecommendations().then(setData).catch(() => undefined); }, []);
  const varieties = data?.varieties.filter((v) => v.crop === crop).slice(0, 8) ?? [];
  const msp = data?.msp.filter((m) => m.crop === crop) ?? [];
  return (
    <Card>
      <CardHeader icon={<TopicIcon icon={BookOpenCheck} tone={cropTone(crop).chip} />} title={`Recommended ${crop.toLowerCase()} varieties`} hint="From the PAU Package of Practices, for the whole state. Yields are the handbook's averages." />
      <div className="px-5 pb-5 pt-4 lg:px-6">
        {!data && <Spinner label="Loading recommendations" />}
        {data && varieties.length === 0 && <p className="py-6 text-sm text-muted">The handbooks in this collection list no varieties for {crop.toLowerCase()}. Choose another crop above.</p>}
        {varieties.length > 0 && (
          <ul className="divide-y divide-line">
            {varieties.map((v) => (
              <li key={v.variety + v.page} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 py-2.5 text-sm">
                <span className="truncate font-medium text-ink">{v.variety}</span>
                <span className="tabular font-semibold text-ink">{v.yield_kg_ha.toLocaleString("en-IN")} <span className="font-normal text-muted">kg/ha</span></span>
                <span className="text-xs text-muted">{v.season}, handbook page {v.page}</span>
              </li>
            ))}
          </ul>
        )}
        {msp.length > 0 && (
          <div className="mt-4 rounded-md bg-surface-sunk p-4">
            <p className="text-sm font-semibold text-ink">Minimum support price</p>
            <ul className="mt-1 space-y-1 text-sm text-muted">
              {msp.map((m) => (
                <li key={m.grade} className="flex justify-between gap-3">
                  <span>{m.grade}, {m.season}</span>
                  <span className="tabular font-semibold text-ink">₹{m.price.toLocaleString("en-IN")} per quintal</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
