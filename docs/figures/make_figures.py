"""
make_figures.py - draw the report, poster and presentation figures from the knowledge base.

    python docs/figures/make_figures.py          # writes docs/figures/*.png (300 dpi) and *.gif

Every number comes from db/punjab_agri.db, eval/*.csv / *.json or eval/queries/query_results.json.
Boundaries: docs/figures/data (see SOURCE.md for provenance and the Survey of India caveat).
"""
import csv
import json
import os
import sqlite3
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import colors as mcolors  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
DB = os.path.join(ROOT, "db", "punjab_agri.db")

INK, MUTED, LINE, SUNK = "#0e2238", "#4a5d73", "#c9d4e2", "#f4f8fc"
COBALT, GREEN, AMBER, RED, TEAL, VIOLET = "#1746d1", "#0a7641", "#b7791f", "#c2410c", "#0f7c8c", "#6d3fc0"
WATER = ["#e8f1fb", "#bcd6f0", "#7fb0de", "#3f83c4", "#1c5c9e", "#0b3a6e"]
WHEAT = ["#fdf5e1", "#f6dd9c", "#e9bb53", "#cf9128", "#a5670f", "#6e4206"]
GEO_ALIASES = {"S.A.S. Nagar": "Sahibzada Ajit Singh Nagar", "Shahid Bhagat Singh Nagar": "Shaheed Bhagat Singh Nagar",
               "Ferozepur": "Firozpur"}
SHORT = {"Sahibzada Ajit Singh Nagar": "SAS Nagar", "Shaheed Bhagat Singh Nagar": "SBS Nagar",
         "Sri Muktsar Sahib": "Muktsar", "Fatehgarh Sahib": "Fatehgarh S."}

plt.rcParams.update({"font.family": ["Carlito", "DejaVu Sans"], "font.size": 9, "axes.edgecolor": LINE,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
                     "axes.spines.top": False, "axes.spines.right": False, "savefig.dpi": 300,
                     "savefig.bbox": "tight", "savefig.facecolor": "white"})


def counts():
    return {t: q(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("extracted_records", "rag_chunks", "lgd_locations")}


def q(sql, *args):
    with sqlite3.connect(DB) as conn:
        return conn.execute(sql, args).fetchall()


def load_geo(name):
    with open(os.path.join(HERE, "data", name), encoding="utf-8") as handle:
        return json.load(handle)["features"]


def rings(feature):
    for poly in feature["geometry"]["coordinates"]:
        yield poly[0]


def centroid(feature):
    best = max(rings(feature), key=len)
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(best, best[1:]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a *= 0.5
    return (cx / (6 * a), cy / (6 * a)) if a else best[0]


PUNJAB = load_geo("punjab_districts.geojson")
for f in PUNJAB:
    f["name"] = GEO_ALIASES.get(f["properties"]["district"], f["properties"]["district"])
LABEL_NUDGE = {"Fatehgarh Sahib": (0.0, 0.03), "Barnala": (0.0, -0.02), "Faridkot": (-0.02, 0.02),
               "Kapurthala": (-0.05, 0.03), "Sahibzada Ajit Singh Nagar": (0.02, -0.04), "Moga": (0.02, 0.0), "Jalandhar": (0.0, 0.05)}


def draw_punjab(ax, values=None, cmap=None, norm=None, labels=True, fontsize=6.2, missing="#eef1f5", edge="white",
                highlight=None, value_fmt=None):
    for f in PUNJAB:
        v = values.get(f["name"]) if values is not None else None
        face = cmap(norm(v)) if (values is not None and v is not None) else missing
        for ring in rings(f):
            ax.add_patch(Polygon(ring, closed=True, facecolor=face, edgecolor=edge, linewidth=0.6))
        if highlight and f["name"] in highlight:
            for ring in rings(f):
                ax.add_patch(Polygon(ring, closed=True, facecolor="none", edgecolor=INK, linewidth=1.3))
        if labels:
            x, y = centroid(f)
            dx, dy = LABEL_NUDGE.get(f["name"], (0, 0))
            dark = values is not None and v is not None and norm(v) > 0.55
            text = SHORT.get(f["name"], f["name"])
            if value_fmt and v is not None:
                text += "\n" + value_fmt(v)
            ax.text(x + dx, y + dy, text, ha="center", va="center", fontsize=fontsize, linespacing=0.95,
                    color="white" if dark else INK)
    ax.set_xlim(73.8, 77.0)
    ax.set_ylim(29.5, 32.6)
    ax.set_aspect(1 / 0.85)  # cos(31.5 deg) keeps the shape true
    ax.axis("off")


def colorbar(fig, ax, cmap, norm, label, ticks=None):
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    cb = fig.colorbar(sm, ax=ax, orientation="horizontal", fraction=0.04, pad=0.02, aspect=30, ticks=ticks)
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=7, length=0)
    cb.set_label(label, fontsize=7.5, color=MUTED)
    return cb


# ---------------------------------------------------------------------------
def fig_study_area():
    rows = q("SELECT location_name, value FROM extracted_records WHERE source='ICRISAT_DLD_Crops' AND crop='Wheat' "
             "AND variable='YIELD' AND period='2019'")
    values = dict(rows)
    cmap = mcolors.LinearSegmentedColormap.from_list("wheat", WHEAT)
    norm = mcolors.Normalize(vmin=4200, vmax=5800)
    fig = plt.figure(figsize=(7.2, 5.4))
    ax = fig.add_axes([0.0, 0.08, 0.78, 0.9])
    draw_punjab(ax, values, cmap, norm, value_fmt=lambda v: f"{v / 1000:.2f} t/ha")
    cax = fig.add_axes([0.08, 0.06, 0.6, 0.025])
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=norm)
    cb = fig.colorbar(sm, cax=cax, orientation="horizontal")
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=7, length=0)
    cb.set_label("Wheat yield 2019, kg/ha (ICRISAT District Level Database)", fontsize=7.5, color=MUTED)
    inset = fig.add_axes([0.74, 0.52, 0.26, 0.44])
    for f in load_geo("india_states_lowres.geojson"):
        is_pb = f["properties"]["st_nm"] == "Punjab"
        for ring in rings(f):
            inset.add_patch(Polygon(ring, closed=True, facecolor=RED if is_pb else "#d9e1ea",
                                    edgecolor=RED if is_pb else "#d9e1ea", linewidth=0.3))
    inset.set_xlim(67.5, 98)
    inset.set_ylim(6, 37.5)
    inset.set_aspect(1.05)
    inset.axis("off")
    inset.text(83, 8.5, "India", fontsize=7, color=MUTED)
    inset.annotate("Punjab", xy=(75.4, 31.0), xytext=(80.5, 33.8), fontsize=7, color=RED,
                   arrowprops={"arrowstyle": "-", "color": RED, "lw": 0.6})
    # scale bar (~50 km at 31 N: 1 deg lon = 95.5 km)
    ax.plot([74.0, 74.0 + 50 / 95.5], [29.62, 29.62], color=INK, lw=1.5)
    ax.text(74.0 + 25 / 95.5, 29.66, "50 km", ha="center", fontsize=6.5)
    ax.annotate("N", xy=(76.85, 32.5), xytext=(76.85, 32.25), ha="center", fontsize=8, fontweight="bold",
                arrowprops={"arrowstyle": "-|>", "color": INK, "lw": 0.8})
    (prod,), (area,) = (q("SELECT SUM(value) FROM extracted_records WHERE source='ICRISAT_DLD_Crops' AND crop='Wheat' "
                          f"AND variable='{v}' AND period='2019' AND is_missing=0") [0] for v in ("PRODUCTION", "AREA"))
    fig.text(0.78, 0.47, "22 districts, 50,362 km²\n2019 state wheat yield:\n"
             f"{prod / area * 1000:,.0f} kg/ha\n(production / area)", fontsize=7.5, color=INK, va="top")
    fig.text(0.0, -0.035, "Boundaries: Census 2011 district layer (udit-001/india-maps-data); not an authenticated Survey of India map.",
             fontsize=5.8, color=MUTED)
    fig.savefig(os.path.join(HERE, "fig1_study_area.png"))
    plt.close(fig)


# ---------------------------------------------------------------------------
def box(ax, x, y, w, h, title, body="", face="white", edge=LINE, title_color=INK, size=8.2, body_size=6.6):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.0,rounding_size=0.12", facecolor=face,
                                edgecolor=edge, linewidth=0.9))
    ax.text(x + 0.12, y + h - 0.14, title, ha="left", va="top", fontsize=size, fontweight="bold", color=title_color)
    if body:
        ax.text(x + 0.12, y + h - 0.42, body, ha="left", va="top", fontsize=body_size, color=MUTED, linespacing=1.25)


def arrow(ax, a, b, color=MUTED, style="-|>", ls="-"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle=style, mutation_scale=8, color=color, linewidth=0.9, linestyle=ls,
                                 shrinkA=0, shrinkB=0))


def fig_architecture():
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    ax.set_xlim(0, 14.8)
    ax.set_ylim(0, 9.2)
    ax.axis("off")
    # sources
    srcs = [("ICRISAT DLD workbooks", "crops 1997-2019, groundwater", COBALT),
            ("Agmarknet mandi prices", "keyless API + JSON cache", COBALT),
            ("PAU Packages of Practices", "Rabi 2025-26, Kharif 2026 PDFs", GREEN),
            ("Changi Kheti (Punjabi)", "font-mapped / scanned PDF", VIOLET),
            ("IMD + PAU Farmer Portal", "23 district pages, HTML", TEAL)]
    for i, (t, b, c) in enumerate(srcs):
        y = 7.6 - i * 1.55
        box(ax, 0.1, y, 3.0, 1.2, t, b, edge=c, title_color=c, size=7.4, body_size=6.2)
    ax.text(0.1, 9.05, "Sources", fontsize=8, color=MUTED, va="top")
    # router
    box(ax, 3.9, 3.6, 2.5, 2.2, "Smart router", "code rules on file type,\nURL and keywords;\nSmolLM3 only for\nambiguous queries",
        face=SUNK, edge=INK, size=8)
    ax.text(3.9, 9.05, "Orchestrator (run.py)", fontsize=8, color=MUTED, va="top")
    for i in range(5):
        arrow(ax, (3.1, 8.2 - i * 1.55), (3.9, 4.7))
    agents = [("structured_api_agent", "openpyxl / JSON, LGD join", COBALT),
              ("document_rag_agent", "PyMuPDF tables + prose, chunks", GREEN),
              ("vernacular_ocr_agent", "font map / Tesseract pan", VIOLET),
              ("ocr_vocabulary_agent", "Gurmukhi lexicon, numerals", VIOLET),
              ("web_scraper_agent", "BeautifulSoup, snapshot fallback", TEAL)]
    ax.text(7.1, 9.05, "Agents", fontsize=8, color=MUTED, va="top")
    for i, (t, b, c) in enumerate(agents):
        y = 7.6 - i * 1.55
        box(ax, 7.1, y, 3.1, 1.2, t, b, edge=c, title_color=c, size=7.2, body_size=6.2)
        arrow(ax, (6.4, 4.7), (7.1, y + 0.6))
    box(ax, 11.0, 4.9, 3.7, 2.6, "Validation + unified store",
        f"db/validation.sql range and unit rules\nSQLite: lgd_locations,\nextracted_records ({counts()['extracted_records']:,}),\nrag_chunks ({counts()['rag_chunks']:,})\nevery row: source_locator, run_id",
        face="#eef6f1", edge=GREEN, title_color=GREEN, size=7.6, body_size=6.3)
    for i in range(5):
        arrow(ax, (10.2, 8.2 - i * 1.55), (11.0, 6.2))
    box(ax, 11.0, 1.2, 3.7, 3.0, "Answers",
        "query_agent: rank / trend / lookup /\nprovenance by SQL\nBM25 passages with citations\nFastAPI + React site, CLI\nLangSmith traces, logs/",
        face="#eef2fd", edge=COBALT, title_color=COBALT, size=7.6, body_size=6.3)
    arrow(ax, (12.85, 4.9), (12.85, 4.2), color=INK)
    box(ax, 3.9, 0.0, 6.3, 1.2, "SmolLM3-3B + QLoRA adapter (r = 16)",
        "summaries and unseen-layout extraction; DISABLE_LOCAL_LLM=1\nfalls back to the deterministic extractors",
        face="white", edge=AMBER, title_color=AMBER, size=7.4, body_size=6.2)
    arrow(ax, (5.15, 1.2), (5.15, 3.6), color=AMBER, ls="--")
    arrow(ax, (10.2, 0.6), (11.0, 1.6), color=AMBER, ls="--")
    fig.savefig(os.path.join(HERE, "fig2_architecture.png"))
    plt.close(fig)


# ---------------------------------------------------------------------------
def fig_er():
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    ax.set_xlim(0, 14.4)
    ax.set_ylim(0, 6.8)
    ax.axis("off")

    def table(x, y, w, name, cols, color):
        h = 0.5 + 0.34 * len(cols)
        ax.add_patch(FancyBboxPatch((x, y - h), w, h, boxstyle="round,pad=0,rounding_size=0.1", facecolor="white",
                                    edgecolor=color, linewidth=1.0))
        ax.add_patch(FancyBboxPatch((x, y - 0.5), w, 0.5, boxstyle="round,pad=0,rounding_size=0.1", facecolor=color,
                                    edgecolor=color, linewidth=1.0))
        ax.text(x + 0.15, y - 0.25, name, color="white", fontsize=8, fontweight="bold", va="center")
        for i, (col, kind) in enumerate(cols):
            yy = y - 0.5 - 0.34 * i - 0.17
            ax.text(x + 0.15, yy, col, fontsize=6.6, va="center", color=INK,
                    fontweight="bold" if kind in ("PK", "FK") else "normal")
            ax.text(x + w - 0.15, yy, kind, fontsize=6, va="center", ha="right", color=MUTED)
        return h

    table(0.2, 6.5, 3.6, "lgd_locations", [("lgd_code", "PK"), ("canonical_name", "unique"),
                                           ("admin_level", "STATE / DISTRICT")], COBALT)
    table(5.0, 6.5, 4.4, "extracted_records", [("record_id", "PK"), ("location_lgd", "FK"), ("location_name", "text"),
                                               ("crop / variety_or_context", "text"), ("period", "YYYY | YYYY-YY | date"),
                                               ("variable", "text"), ("raw_value / raw_unit", "as printed"),
                                               ("value / unit", "canonical"), ("is_missing", "0 / 1"),
                                               ("source / source_type", "text"), ("source_locator", "page, row, cell"),
                                               ("agent / run_id", "text")], GREEN)
    table(10.6, 6.5, 3.6, "rag_chunks", [("chunk_id", "PK"), ("source / source_locator", "unique"), ("crop", "text"),
                                         ("language_original", "pa / en"), ("text_original", "text"),
                                         ("text_english", "text"), ("agent / run_id", "text")], TEAL)
    arrow(ax, (5.0, 5.66), (3.8, 5.66), color=INK)
    ax.text(4.4, 5.8, "N : 1", fontsize=6.5, ha="center", color=MUTED)
    arrow(ax, (10.6, 4.3), (9.4, 4.3), color=MUTED, ls="--", style="-")
    ax.text(10.0, 4.4, "same source\n+ locator", fontsize=6, ha="center", va="bottom", color=MUTED)
    ax.text(0.2, 4.4, f"{counts()['extracted_records']:,} records, 22 districts + state\n{counts()['rag_chunks']:,} chunks, {counts()['lgd_locations']} LGD codes\nUNIQUE(source, locator, crop,\n  location, period, variable)\nschema: db/schema.sql\nrules: db/validation.sql\ndictionary: db/dictionary.md",
            fontsize=6.6, color=MUTED, va="top", linespacing=1.4)
    ax.set_ylim(1.6, 6.8)
    fig.savefig(os.path.join(HERE, "fig3_er_diagram.png"))
    plt.close(fig)


# ---------------------------------------------------------------------------
GW = "GROUNDWATER_DEPTH_DUG_WELL_PRE_MONSOON"


def groundwater(year):
    return dict(q("SELECT location_name, value FROM extracted_records WHERE variable=? AND period=? AND is_missing=0", GW, str(year)))


def fig_spatiotemporal():
    cmap = mcolors.LinearSegmentedColormap.from_list("water", WATER)
    norm = mcolors.Normalize(vmin=0, vmax=25)
    fig = plt.figure(figsize=(7.4, 4.3))
    years = (1997, 2007, 2017)
    for i, year in enumerate(years):
        ax = fig.add_axes([i * 0.25, 0.36, 0.25, 0.6])
        vals = groundwater(year)
        draw_punjab(ax, {k: min(v, 25) for k, v in vals.items()}, cmap, norm, labels=False)
        ax.set_title(str(year), fontsize=10, color=INK, pad=2)
    cax = fig.add_axes([0.05, 0.33, 0.65, 0.025])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=cmap, norm=norm), cax=cax, orientation="horizontal")
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=7, length=0)
    cb.set_label("Depth to groundwater before the monsoon, dug wells (m below ground; 25 = 25 m or deeper; grey = no wells reported)",
                 fontsize=7, color=MUTED)
    first, last = groundwater(1997), groundwater(2017)
    common = sorted(set(first) & set(last))
    deeper = [d for d in common if last[d] > first[d]]
    side = fig.add_axes([0.79, 0.4, 0.2, 0.55])
    series = q("SELECT period, AVG(value) FROM extracted_records WHERE variable=? AND is_missing=0 GROUP BY period", GW)
    side.plot([int(p) for p, _ in series], [v for _, v in series], color=COBALT, lw=1.8)
    for name, color in (("Sangrur", RED), ("Ludhiana", AMBER)):
        s = q("SELECT period, value FROM extracted_records WHERE variable=? AND location_name=? AND is_missing=0 ORDER BY period", GW, name)
        side.plot([int(p) for p, _ in s], [v for _, v in s], color=color, lw=1.2)
        side.text(int(s[-1][0]) + 0.5, s[-1][1], name, fontsize=6.5, color=color, va="center")
    side.text(2001, 6.6, "state mean", fontsize=6.5, color=COBALT, va="center")
    side.invert_yaxis()
    side.set_ylabel("m below ground", fontsize=7)
    side.tick_params(labelsize=6.5)
    side.set_xlim(1996, 2023)
    side.set_xticks([2000, 2010, 2017])
    # bar of change by district
    bar = fig.add_axes([0.06, 0.04, 0.92, 0.2])
    change = sorted(((last[d] - first[d], d) for d in common), reverse=True)
    bar.bar(range(len(change)), [c for c, _ in change], color=[RED if c > 0 else COBALT for c, _ in change], width=0.65)
    bar.set_xticks(range(len(change)))
    bar.set_xticklabels([SHORT.get(d, d) for _, d in change], rotation=35, ha="right", fontsize=6)
    bar.axhline(0, color=MUTED, lw=0.6)
    bar.set_ylabel("change 1997→2017, m", fontsize=6.5)
    bar.tick_params(axis="y", labelsize=6.5)
    fig.savefig(os.path.join(HERE, "fig4_groundwater_spatiotemporal.png"))
    plt.close(fig)
    return {"districts": len(common), "deeper": len(deeper), "mean_1997": sum(first[d] for d in common) / len(common),
            "mean_2017": sum(last[d] for d in common) / len(common), "largest": change[0]}


def gif_groundwater():
    from PIL import Image

    cmap = mcolors.LinearSegmentedColormap.from_list("water", WATER)
    norm = mcolors.Normalize(vmin=0, vmax=25)
    frames = []
    years = [int(p) for (p,) in q("SELECT DISTINCT period FROM extracted_records WHERE variable=? ORDER BY period", GW)]
    for year in years:
        fig = plt.figure(figsize=(5.2, 5.0), dpi=150)
        ax = fig.add_axes([0.0, 0.12, 1.0, 0.8])
        vals = groundwater(year)
        draw_punjab(ax, {k: min(v, 25) for k, v in vals.items()}, cmap, norm, labels=True, fontsize=5.5,
                    value_fmt=lambda v: f"{v:.0f} m")
        fig.text(0.04, 0.95, f"{year}", fontsize=20, fontweight="bold", color=INK)
        mean = sum(vals.values()) / len(vals)
        fig.text(0.96, 0.955, f"state mean {mean:.1f} m", fontsize=10, color=COBALT, ha="right")
        cax = fig.add_axes([0.1, 0.08, 0.8, 0.025])
        cb = fig.colorbar(plt.cm.ScalarMappable(cmap=cmap, norm=norm), cax=cax, orientation="horizontal")
        cb.outline.set_visible(False)
        cb.ax.tick_params(labelsize=7, length=0)
        fig.text(0.5, 0.015, "Depth to groundwater before the monsoon (m), ICRISAT DLD", ha="center", fontsize=7, color=MUTED)
        fig.canvas.draw()
        frames.append(Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba()).convert("RGB"))
        plt.close(fig)
    durations = [700] * (len(frames) - 1) + [2500]
    frames[0].save(os.path.join(HERE, "anim_groundwater_1996_2017.gif"), save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)


# ---------------------------------------------------------------------------
def metrics():
    with open(os.path.join(ROOT, "eval", "phase2_metrics.csv"), encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def fig_results():
    with open(os.path.join(ROOT, "eval", "results.json"), encoding="utf-8") as handle:
        cases = json.load(handle)["field_f1"]["cases"]
    agents = ["document_rag_agent", "structured_api_agent", "web_scraper_agent", "ocr_vocabulary_agent"]
    labels = ["Document\n(PAU PDFs)", "Structured\n(ICRISAT, Agmarknet)", "Web\n(IMD, PAU portal)", "OCR\n(Punjabi bulletin)"]
    stats = []
    for a in agents:
        cs = [c for c in cases if c["agent"] == a]
        n = len(cs)
        stats.append((sum(c["precision"] for c in cs) / n, sum(c["recall"] for c in cs) / n, sum(c["f1"] for c in cs) / n, n))
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    width = 0.25
    for j, (name, color) in enumerate((("Precision", COBALT), ("Recall", TEAL), ("F1", GREEN))):
        xs = [i + (j - 1) * width for i in range(len(agents))]
        vals = [s[j] for s in stats]
        ax.bar(xs, vals, width=width * 0.9, color=color, label=name)
        for x, v in zip(xs, vals):
            ax.text(x, v + 0.015, f"{v:.2f}", ha="center", fontsize=6.3, color=INK)
    ax.set_xticks(range(len(agents)))
    ax.set_xticklabels([f"{l}\nn = {s[3]}" for l, s in zip(labels, stats)], fontsize=7)
    ax.set_ylim(0, 1.12)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.axhline(0.85, color=AMBER, lw=0.8, ls="--")
    ax.text(-0.55, 0.865, "target 0.85", fontsize=6.3, color=AMBER, ha="left")
    ax.tick_params(axis="y", labelsize=6.5)
    ax.legend(frameon=False, fontsize=7, ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.16))
    ax.grid(axis="y", color=LINE, lw=0.4)
    ax.set_axisbelow(True)
    fig.savefig(os.path.join(HERE, "fig5_results_by_agent.png"))
    plt.close(fig)


def fig_adapter():
    with open(os.path.join(ROOT, "eval", "adapter_comparison.csv"), encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    groups = {"Prose pages\n(full reference)": [r for r in rows if r["reference_coverage"] == "full"],
              "Appendix tables\n(sampled reference)": [r for r in rows if r["reference_coverage"] != "full"],
              "All held-out\ncases": rows}
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    for i, (label, rs) in enumerate(groups.items()):
        base = sum(float(r["base_f1"]) for r in rs) / len(rs)
        adapter = sum(float(r["adapter_f1"]) for r in rs) / len(rs)
        parser = sum(float(r["agent_parser_f1"]) for r in rs) / len(rs)
        for j, (v, c) in enumerate(((base, "#9aa8b8"), (adapter, AMBER), (parser, GREEN))):
            ax.bar(i + (j - 1) * 0.26, v, width=0.24, color=c)
            ax.text(i + (j - 1) * 0.26, v + 0.02, f"{v:.2f}", ha="center", fontsize=6.3)
    ax.set_xticks(range(3))
    ax.set_xticklabels([f"{g}\nn = {len(rs)}" for g, rs in groups.items()], fontsize=7)
    ax.set_ylim(0, 1.15)
    ax.set_ylabel("field F1", fontsize=7)
    ax.tick_params(axis="y", labelsize=6.5)
    from matplotlib.patches import Patch

    ax.legend(handles=[Patch(color="#9aa8b8", label="SmolLM3-3B base"), Patch(color=AMBER, label="+ QLoRA adapter"),
                       Patch(color=GREEN, label="rule-based parser")], frameon=False, fontsize=6.5, ncol=3,
              loc="upper center", bbox_to_anchor=(0.5, 1.15))
    ax.grid(axis="y", color=LINE, lw=0.4)
    ax.set_axisbelow(True)
    fig.savefig(os.path.join(HERE, "fig6_adapter_vs_base.png"))
    plt.close(fig)


def fig_rice_wheat():
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    for crop, color in (("Wheat", AMBER), ("Rice (Paddy)", GREEN)):
        s = q("SELECT period, SUM(value)/1e6 FROM extracted_records WHERE source='ICRISAT_DLD_Crops' AND crop=? "
              "AND variable='AREA' AND is_missing=0 GROUP BY period ORDER BY period", crop)
        ax.plot([int(p) for p, _ in s], [v for _, v in s], color=color, lw=1.8)
        ax.text(int(s[-1][0]) + 0.4, s[-1][1], crop.replace(" (Paddy)", ""), color=color, fontsize=7, va="center")
    ax.set_ylabel("million ha", fontsize=7)
    ax.set_xlim(1997, 2022)
    ax.tick_params(labelsize=6.5)
    ax.grid(axis="y", color=LINE, lw=0.4)
    fig.savefig(os.path.join(HERE, "fig7_rice_wheat_area.png"))
    plt.close(fig)


def fig_groundwater_change_map(name="fig8_groundwater_change_map.png", size=(6.8, 7.8)):
    """Portrait district map of the change in pre-monsoon dug-well depth 1997->2017, with an India locator."""
    first, last = groundwater(1997), groundwater(2017)
    change = {d: last[d] - first[d] for d in set(first) & set(last)}
    cmap = mcolors.LinearSegmentedColormap.from_list("div", ["#1c5c9e", "#7fb0de", "#eef1f5", "#f2a37a", "#c2410c", "#7a1f05"])
    norm = mcolors.TwoSlopeNorm(vmin=-6, vcenter=0, vmax=12)
    fig = plt.figure(figsize=size)
    ax = fig.add_axes([0.0, 0.2, 1.0, 0.78])
    draw_punjab(ax, {k: max(min(v, 12), -6) for k, v in change.items()}, cmap, norm, labels=True, fontsize=6.4, missing="#c9ced6",
                value_fmt=lambda v: f"{v:+.1f} m")
    # the label shows the clipped value; restore Sangrur's true change in its label
    for t in ax.texts:
        if t.get_text().startswith("Sangrur"):
            t.set_text(f"Sangrur\n{change['Sangrur']:+.1f} m")
    cax = fig.add_axes([0.08, 0.15, 0.84, 0.022])
    cb = fig.colorbar(plt.cm.ScalarMappable(cmap=cmap, norm=norm), cax=cax, orientation="horizontal", ticks=[-6, -3, 0, 3, 6, 9, 12])
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=7, length=0)
    cb.set_label("Change in pre-monsoon depth to water, dug wells, 1997→2017 (m; red = deeper)", fontsize=7.5, color=MUTED)
    inset = fig.add_axes([0.66, 0.66, 0.33, 0.33])
    for f in load_geo("india_states_lowres.geojson"):
        pb = f["properties"]["st_nm"] == "Punjab"
        for ring in rings(f):
            inset.add_patch(Polygon(ring, closed=True, facecolor=RED if pb else "#d9e1ea", edgecolor=RED if pb else "#d9e1ea", lw=0.3))
    inset.set_xlim(67.5, 98); inset.set_ylim(6, 37.5); inset.set_aspect(1.05); inset.axis("off")
    inset.text(82, 9, "India", fontsize=7, color=MUTED)
    fig.text(0.04, 0.035, "Grey: no wells reported in both years. Boundaries: Census 2011 layer (udit-001/india-maps-data),\n"
             "not an authenticated Survey of India map. Data: ICRISAT District Level Database.", fontsize=5.8, color=MUTED)
    fig.savefig(os.path.join(HERE, name))
    plt.close(fig)


if __name__ == "__main__":
    fig_groundwater_change_map()
    fig_study_area()
    fig_architecture()
    fig_er()
    summary = fig_spatiotemporal()
    fig_results()
    fig_adapter()
    fig_rice_wheat()
    gif_groundwater()
    print("groundwater summary:", summary)
    print("written to", HERE)
