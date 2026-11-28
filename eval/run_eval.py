"""
run_eval.py - measures M1-M18 from the repository and writes the standard metrics report.

    python run.py                 # build the stores (once)
    python eval/run_e2e.py --fresh  # end-to-end runs for M6-M9 and M11-M13
    python eval/run_eval.py       # everything else, then eval/phase2_metrics.csv

Rules this script follows:
  * Every number is computed here from files, the databases and saved model outputs. Nothing is typed in.
  * One field match rule and one normalisation (eval/scoring.py) for every agent and every model.
  * Recall is over all reference fields. Precision is over all predicted fields.
  * A metric that cannot be measured on this machine is written with an empty value and a note
    saying what is needed (M5 needs the instructor's surprise items).

Outputs: eval/phase2_metrics.csv, eval/adapter_comparison.csv, eval/results.json
"""

import csv
import glob
import hashlib
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "eval"))
os.chdir(ROOT)

import provenance  # noqa: E402
from scoring import macro, parse_model_json, score  # noqa: E402
from agents import unified_store  # noqa: E402

DB = "db/punjab_agri.db"
CASES, REFS, PREDS = "eval/cases", "eval/reference", "eval/predictions"
TRAIN_FILES = sorted(glob.glob("eval/cases/train/*.jsonl"))
GROUP_OF = {"structured_api_agent": "Database", "document_rag_agent": "Document",
            "web_scraper_agent": "Web", "ocr_vocabulary_agent": "OCR_Document"}
TARGETS = {  # id: (name, floor, target)
    "M1": ("Source mapping coverage", 0.5, 1.0), "M2": ("Implementation coverage", 0.2, 0.6),
    "M3": ("Field-level F1 (eval set)", 0.5, 0.85), "M4": ("Provenance accuracy", 0.6, 0.95),
    "M5": ("Surprise-item F1", 0.3, 0.75), "M6": ("Tool selection accuracy", 0.6, 0.9),
    "M7": ("Tool input accuracy", 0.6, 0.9), "M8": ("Trajectory match", 0.5, 0.8),
    "M9": ("Task completion", 0.5, 0.9), "M10": ("Groundedness", 0.7, 0.95),
    "M11": ("End-to-end workflow success", 0.5, 0.9), "M12": ("Automation rate", 0.3, 0.8),
    "M13": ("Redundant call ratio", 0.5, 0.1), "M14": ("Mandatory field completeness", 0.8, 1.0),
    "M15": ("Validation pass rate", 0.7, 0.98), "M16": ("Duplicate rate", 0.1, 0.0),
    "M17": ("Live trace-back", 1, 3), "M18": ("Adapter comparison (delta F1)", 0, 0),
}
rows: List[Dict[str, Any]] = []
details: Dict[str, Any] = {}


def emit(metric: str, scope: str, value: Optional[float], n_cases: int, evidence: str, notes: str) -> None:
    name, floor, target = TARGETS[metric] if metric in TARGETS else (notes, 0, 0)
    if metric.startswith("TELEM"):
        name, notes = notes, "Reported, not scored (Phase 3 baseline)"
    rows.append({"metric_id": metric, "metric_name": name, "scope": scope,
                 "value": "" if value is None else round(value, 4), "floor": floor, "target": target,
                 "n_cases": n_cases, "tool_or_evidence": evidence, "notes": notes})


def load_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def db_rows(sql: str, params: Tuple = ()) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    out = [dict(r) for r in conn.execute(sql, params)]
    conn.close()
    return out


# ---------------------------------------------------------------------------
# M1, M2: source map against the Phase 1 inventory
# ---------------------------------------------------------------------------
def sources() -> None:
    inventory = list(csv.DictReader(open("docs/Punjab-Phase-1-Submission.csv", encoding="utf-8-sig", errors="replace")))
    mapped = list(csv.DictReader(open("docs/source_agent_map.csv", encoding="utf-8-sig")))
    with_agent = [m for m in mapped if m.get("Agent", "").strip()]
    implemented = [m for m in mapped if m.get("Status", "").strip().lower() in ("done", "partial")]
    n = len(inventory)
    counts = defaultdict(int)
    for m in mapped:
        counts[m.get("Status", "").strip().lower()] += 1
    emit("M1", "end_to_end", len(with_agent) / n, n, "docs/source_agent_map.csv",
         f"{len(with_agent)}/{n} Phase 1 inventory sources mapped to an agent")
    emit("M2", "end_to_end", len(implemented) / n, n, "docs/source_agent_map.csv",
         f"{len(implemented)}/{n} done or partial ({dict(counts)})")


# ---------------------------------------------------------------------------
# Contamination: evaluation inputs against the adapter's training data
# ---------------------------------------------------------------------------
def contamination() -> Dict[str, Any]:
    train_hashes, train_pages = set(), set()
    for path in TRAIN_FILES:
        for line in open(path, encoding="utf-8"):
            if not line.strip():
                continue
            item = json.loads(line)
            user = item["messages"][1]["content"].strip()
            train_hashes.add(hashlib.sha256(user.encode("utf-8")).hexdigest())
            if item.get("pdf_file") and item.get("pdf_page"):
                train_pages.add((os.path.basename(item["pdf_file"]), int(item["pdf_page"])))
    by_hash, by_page = [], []
    for path in sorted(glob.glob(f"{CASES}/doc_case_*.txt")):
        text = open(path, encoding="utf-8").read()
        case_id = os.path.basename(path)[:-4]
        hashes = {hashlib.sha256(open(path, "rb").read()).hexdigest(), hashlib.sha256(text.strip().encode("utf-8")).hexdigest()}
        if hashes & train_hashes:
            by_hash.append(case_id)
        head = re.search(r"PDF_FILE:\s*(\S+)\s*\|\s*PDF_PAGE:\s*(\d+)", text)
        if head and (os.path.basename(head.group(1)), int(head.group(2))) in train_pages:
            by_page.append(case_id)
    return {"train_examples": len(train_hashes), "overlap_by_hash": by_hash, "overlap_by_page": by_page}


# ---------------------------------------------------------------------------
# M3: field-level F1 per agent
# ---------------------------------------------------------------------------
def document_predictions() -> Dict[Tuple[str, int], List[Dict[str, Any]]]:
    """Run the document agent's extractors on both handbooks and index their records by page."""
    from agents.document_rag_agent import extract_pau_fertilizer_and_msp_tables, extract_pau_variety_prose_blocks

    by_page: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for pdf, source, period in (("data/pp_rabi.pdf", "PAU_PoP_Rabi_2025_26", "2025-26"),
                                ("data/pp_kharif.pdf", "PAU_PoP_Kharif_2026", "2026")):
        records = extract_pau_variety_prose_blocks(pdf, source, "eval", period)
        records += extract_pau_fertilizer_and_msp_tables(pdf, source, "eval", period)[0]
        for record in records:
            page = re.search(r"pdf_page=(\d+)", record["source_locator"])
            if page:
                by_page[(os.path.basename(pdf), int(page.group(1)))].append(record)
    return by_page


def audit_reference(case_text: str, fields: List[Dict[str, Any]]) -> Tuple[int, int]:
    """How many reference raw values appear verbatim on the source page (a necessary check, not a human one)."""
    flat = re.sub(r"\s+", " ", case_text)
    found = sum(1 for f in fields if str(f.get("raw_value", "")).strip()
                and re.search(r"(?<![\d.])" + re.escape(str(f["raw_value"]).strip()) + r"(?![\d])", flat))
    return found, len(fields)


def field_f1(clean: bool) -> Dict[str, float]:
    per_agent: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    case_rows: List[Dict[str, Any]] = []

    # Document agent, plus the saved base and adapter model outputs on the same cases
    doc_preds = document_predictions()
    base_scores, adapter_scores, audit_found, audit_total = [], [], 0, 0
    adapter_rows = []
    for path in sorted(glob.glob(f"{CASES}/doc_case_*.txt")):
        case_id = os.path.basename(path)[:-4]
        text = open(path, encoding="utf-8").read()
        head = re.search(r"PDF_FILE:\s*(\S+)\s*\|\s*PDF_PAGE:\s*(\d+)", text)
        pdf, page = os.path.basename(head.group(1)), int(head.group(2))
        ref = load_json(f"{REFS}/{case_id}.json")
        fields = ref["reference_fields"]
        found, total = audit_reference(text, fields)
        audit_found, audit_total = audit_found + found, audit_total + total
        coverage = ref.get("coverage", "full")
        agent = score(doc_preds.get((pdf, page), []), fields, coverage)
        per_agent["document_rag_agent"].append(agent)
        saved = load_json(f"{PREDS}/{case_id}_preds.json") if os.path.exists(f"{PREDS}/{case_id}_preds.json") else {}
        base = score(parse_model_json(saved.get("base_raw", "")), fields, coverage)
        adapter = score(parse_model_json(saved.get("adapter_raw", "")), fields, coverage)
        base_scores.append(base)
        adapter_scores.append(adapter)
        case_rows.append({"case_id": case_id, "agent": "document_rag_agent", **agent})
        adapter_rows.append({
            "case_id": case_id, "pdf_file": f"data/{pdf}", "pdf_page": page, "source": ref.get("source", ""),
            "input_sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "train_overlap_by_hash": int(case_id in details["contamination"]["overlap_by_hash"]),
            "train_overlap_by_page": int(case_id in details["contamination"]["overlap_by_page"]),
            "ref_fields_count": len(fields), "reference_coverage": coverage,
            "base_model": "HuggingFaceTB/SmolLM3-3B (Base)",
            "base_precision": base["precision"], "base_recall": base["recall"], "base_f1": base["f1"],
            "adapter_model": "HuggingFaceTB/SmolLM3-3B + PAU-QLoRA (r=16, alpha=32)",
            "adapter_precision": adapter["precision"], "adapter_recall": adapter["recall"], "adapter_f1": adapter["f1"],
            "delta_f1": round(adapter["f1"] - base["f1"], 4),
            "agent_parser_f1": agent["f1"],
            "error_analysis": f"base {base['correct']}/{base['predicted']} predicted fields correct; "
                              f"adapter {adapter['correct']}/{adapter['predicted']} correct of {adapter['reference']} reference fields",
        })

    # Structured agent: database rows for the Excel row of each case
    for path in sorted(glob.glob(f"{CASES}/structured_api_agent/*.json")):
        case = load_json(path)
        preds = db_rows("SELECT * FROM extracted_records WHERE source = 'ICRISAT_DLD_Crops' AND source_locator LIKE ?",
                        (f"%;row={case['excel_row']};%",))
        result = score(preds, load_json(f"{REFS}/{case['case_id']}.json")["reference_fields"])
        per_agent["structured_api_agent"].append(result)
        case_rows.append({"case_id": case["case_id"], "agent": "structured_api_agent", **result})

    # Web agent: scrape each snapshot file into a scratch database
    from agents.web_scraper_agent import PunjabWebScraperAgent

    scratch = "db/_eval_web.db"
    if os.path.exists(scratch):
        os.remove(scratch)
    web = PunjabWebScraperAgent(db_path=scratch)
    for path in sorted(glob.glob(f"{CASES}/web_scraper_agent/*.json")):
        case = load_json(path)
        preds = web.scrape_and_extract(case["input"], use_llm_for_unknown=False)["validated_records"]
        result = score(preds, load_json(f"{REFS}/{case['case_id']}.json")["reference_fields"])
        per_agent["web_scraper_agent"].append(result)
        case_rows.append({"case_id": case["case_id"], "agent": "web_scraper_agent", **result})
    os.remove(scratch)

    # OCR vocabulary agent: facts extracted from each Punjabi page
    from agents.ocr_vocabulary_agent import process_document

    ocr_cache: Dict[str, List[Dict[str, Any]]] = {}
    for path in sorted(glob.glob(f"{CASES}/ocr_vocabulary_agent/*.json")):
        case = load_json(path)
        if case["input"] not in ocr_cache:
            ocr_cache[case["input"]] = process_document(case["input"])["facts"]
        preds = [f for f in ocr_cache[case["input"]] if f";page={case['page']};" in f["source_locator"]]
        result = score(preds, load_json(f"{REFS}/{case['case_id']}.json")["reference_fields"])
        per_agent["ocr_vocabulary_agent"].append(result)
        case_rows.append({"case_id": case["case_id"], "agent": "ocr_vocabulary_agent", **result})

    f1_by_agent = {}
    for agent, scores in sorted(per_agent.items()):
        micro_correct = sum(s["correct"] for s in scores)
        micro_ref = sum(s["reference"] for s in scores)
        f1_by_agent[agent] = macro(scores) if clean else 0.0
        note = (f"macro F1 over {len(scores)} cases; {micro_correct} of {micro_ref} reference fields matched; "
                f"precision {macro(scores, 'precision')}, recall {macro(scores, 'recall')}")
        if agent == "document_rag_agent":
            note += (f"; references were generated by this agent's own extractors, so this is a consistency check: "
                     f"{audit_found}/{audit_total} reference values found verbatim on the source page")
        emit("M3", agent, f1_by_agent[agent], len(scores), "eval/run_eval.py + eval/reference", note)
    for agent, f1 in f1_by_agent.items():
        emit("M3", GROUP_OF[agent], f1, len(per_agent[agent]), "eval/run_eval.py", f"source group of {agent}")
    emit("M3", "end_to_end", sum(f1_by_agent.values()) / len(f1_by_agent), sum(len(v) for v in per_agent.values()),
         "eval/run_eval.py", "macro-average across agents: " + ", ".join(f"{a}={v}" for a, v in f1_by_agent.items()))

    # M18: adapter against base, same cases, same scorer
    with open("eval/adapter_comparison.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(adapter_rows[0].keys()))
        writer.writeheader()
        writer.writerows(adapter_rows)
    base_f1, adapter_f1 = macro(base_scores), macro(adapter_scores)
    emit("M18", "document_rag_agent", adapter_f1 - base_f1, len(adapter_rows), "eval/adapter_comparison.csv",
         f"F1(adapter)={adapter_f1} vs F1(base)={base_f1} on the same {len(adapter_rows)} held-out cases, scored from saved "
         f"model outputs in eval/predictions with one scorer; overlap by hash={len(details['contamination']['overlap_by_hash'])}, "
         f"by page={len(details['contamination']['overlap_by_page'])}")
    details["field_f1"] = {"cases": case_rows, "by_agent": f1_by_agent, "base_f1": base_f1, "adapter_f1": adapter_f1,
                           "reference_audit": {"found": audit_found, "total": audit_total}}
    return f1_by_agent


# ---------------------------------------------------------------------------
# M4, M10, M17: provenance and groundedness by direct check
# ---------------------------------------------------------------------------
def provenance_metrics(per_group: int = 25) -> None:
    results = [provenance.trace(r) for r in provenance.sample_records(per_group)]
    by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_group[r["source_type"]].append(r)
    agent_of = {v: k for k, v in GROUP_OF.items()}
    located, grounded = {}, {}
    for group, items in sorted(by_group.items()):
        located[group] = sum(r["located"] for r in items) / len(items)
        grounded[group] = sum(r["grounded"] for r in items) / len(items)
        emit("M4", agent_of[group], located[group], len(items), "eval/provenance.py",
             f"{sum(r['located'] for r in items)}/{len(items)} sampled {group} rows: the locator leads to the stored value")
        emit("M10", agent_of[group], grounded[group], len(items), "eval/provenance.py (direct check, no LLM judge)",
             f"{sum(r['grounded'] for r in items)}/{len(items)} sampled output fields are present in the cited source unit")
    emit("M4", "end_to_end", sum(located.values()) / len(located), len(results), "eval/provenance.py",
         "macro-average across source groups; sample seed 7")
    emit("M10", "end_to_end", sum(grounded.values()) / len(grounded), len(results), "eval/provenance.py (direct check, no LLM judge)",
         "macro-average across source groups; no judge model is used, so no calibration is required")
    rehearsal = [provenance.trace(r) for r in provenance.sample_records(1, seed=2026)[:3]]
    emit("M17", "end_to_end", float(sum(r["located"] for r in rehearsal)), 3, "python eval/provenance.py --n 3",
         "rehearsal on 3 seeded rows; the evaluator picks the rows live")
    details["provenance"] = {"failures": [r for r in results if not r["located"]][:20], "rehearsal": rehearsal}


# ---------------------------------------------------------------------------
# M6-M9, M11-M13: end-to-end runs
# ---------------------------------------------------------------------------
def collapse(steps: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    out: List[Tuple[str, str, str]] = []
    for step in steps:
        key = (step["agent"], step["tool"])
        if out and (out[-1][0], out[-1][1]) == key:
            out[-1] = (key[0], key[1], out[-1][2] + " " + step.get("args", ""))
        else:
            out.append((key[0], key[1], step.get("args", "")))
    return out


def lcs(a: List[Any], b: List[Any]) -> int:
    table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            table[i + 1][j + 1] = table[i][j] + 1 if x == y else max(table[i][j + 1], table[i + 1][j])
    return table[-1][-1]


def output_is_valid(case: Dict[str, Any], trajectory: Dict[str, Any]) -> bool:
    """Task completion: the run ended COMPLETE and left a schema-valid output of the expected kind."""
    if not trajectory or trajectory.get("status") != "COMPLETE":
        return False
    if case["output"] == "answer":
        return trajectory.get("answer_chars", 0) > 0 and trajectory.get("citations", 0) > 0
    # Rows only reach the store through the schema's CHECK constraints and the agents' validators,
    # so a run that reports written rows has produced schema-valid output.
    key = "chunks" if case["output"] == "chunks" else "records"
    return sum(int(r.get(key, 0)) for r in trajectory.get("agent_runs", [])) > 0


def end_to_end() -> None:
    if not os.path.exists("eval/e2e_results.json"):
        for metric in ("M6", "M7", "M8", "M9", "M11", "M13"):
            emit(metric, "end_to_end", None, 0, "eval/run_e2e.py", "not measured: run `python eval/run_e2e.py --fresh` first")
        return
    spec = {c["id"]: c for c in load_json(f"{CASES}/e2e_cases.json")["cases"]}
    results = load_json("eval/e2e_results.json")["results"]
    tool_ok = tool_total = arg_ok = arg_total = matched = completed = with_ref = 0
    extra_calls = total_calls = retries = fault_ok = fault_runs = 0
    per_case = []
    for result in results:
        case, trajectory = spec[result["id"]], result["trajectory"]
        done = bool(trajectory) and result["exit_code"] == 0 and trajectory.get("status") == "COMPLETE"
        if case.get("fault_injection"):
            fault_runs += 1
            fault_ok += int(done and "RECOVERED" in open("logs/automation_log.csv", encoding="utf-8").read())
        valid = output_is_valid(case, trajectory)
        completed += int(valid)
        entry = {"id": result["id"], "complete": done, "valid_output": valid, "wall_sec": result["wall_sec"]}
        if trajectory:
            retries += trajectory.get("retries", 0)
        if case["steps"] is not None and trajectory:
            with_ref += 1
            observed = collapse(trajectory["steps"])
            reference = [(a, t) for a, t, _ in case["steps"]]
            names = [(a, t) for a, t, _ in observed]
            common = lcs(names, reference)
            tool_ok, tool_total = tool_ok + common, tool_total + len(names)
            for agent, tool, args in observed:
                expected = next((frags for a, t, frags in case["steps"] if (a, t) == (agent, tool)), None)
                arg_total += 1
                arg_ok += int(expected is not None and all(f in args for f in expected))
            matched += int(names == reference and trajectory["target_agent"] == case["target_agent"])
            extra_calls += max(0, len(names) - len(reference))
            total_calls += len(names) + trajectory.get("llm_calls", 0)
            entry.update(strict_match=names == reference, observed=[f"{a}.{t}" for a, t in names])
        per_case.append(entry)
    n = len(results)
    emit("M6", "end_to_end", tool_ok / tool_total if tool_total else None, with_ref, "eval/e2e_results.json vs eval/cases/e2e_cases.json",
         f"{tool_ok}/{tool_total} observed tool calls are in the reference trajectory (own matcher; AgentEvals not used)")
    emit("M7", "end_to_end", arg_ok / arg_total if arg_total else None, with_ref, "eval/e2e_results.json vs eval/cases/e2e_cases.json",
         f"{arg_ok}/{arg_total} tool calls carry the expected arguments (file, source, strategy, target agent)")
    emit("M8", "end_to_end", matched / with_ref if with_ref else None, with_ref, "strict match, repeated tool collapsed",
         f"{matched}/{with_ref} runs match the reference trajectory exactly")
    emit("M9", "end_to_end", completed / n, n, "eval/run_eval.py output_is_valid()",
         f"{completed}/{n} runs end with a schema-valid output (validated records, indexed chunks or a cited answer)")
    complete_runs = sum(e["complete"] for e in per_case)
    emit("M11", "end_to_end", complete_runs / n, n, "eval/e2e_results.json",
         f"{complete_runs}/{n} runs reach COMPLETE; fault injection handled: {'yes' if fault_runs and fault_ok == fault_runs else 'no'} "
         f"({fault_ok}/{fault_runs})")
    emit("M13", "end_to_end", extra_calls / total_calls if total_calls else None, with_ref, "eval/e2e_results.json",
         f"{extra_calls} calls beyond the reference trajectory out of {total_calls}; {retries} automatic retries/fallbacks reported separately")
    wall = [r["wall_sec"] for r in results if not spec[r["id"]].get("fault_injection")]
    emit("TELEM_1", "end_to_end", sum(wall) / len(wall), len(wall), "eval/e2e_results.json", "Average latency per input (sec)")
    emit("TELEM_3", "end_to_end", float(retries), n, "logs/trajectories.jsonl", "Total automatic retries and fallbacks")
    details["end_to_end"] = per_case


def automation() -> None:
    path = "logs/automation_log.csv"
    if not os.path.exists(path):
        emit("M12", "end_to_end", None, 0, path, "not measured: no automation log")
        return
    log = list(csv.DictReader(open(path, encoding="utf-8")))
    inputs = [r for r in log if not r["stage"].startswith(("0_", "5_"))]  # routing and answering are not inputs
    manual = [r for r in inputs if str(r.get("manual_intervention", "0")).strip() == "1"]
    fallbacks = [r for r in inputs if not r["fallback_or_manual_intervention"].upper().startswith("NONE")]
    emit("M12", "end_to_end", (len(inputs) - len(manual)) / len(inputs) if inputs else None, len(inputs), path,
         f"{len(inputs) - len(manual)}/{len(inputs)} inputs completed with no manual intervention; "
         f"{len(fallbacks)} used an automatic fallback (cache or snapshot), listed in the log")


def database() -> None:
    checks = unified_store.run_validation_queries(DB)
    total = checks["m14"][1]
    groups = db_rows("SELECT source_type, COUNT(*) AS n FROM extracted_records GROUP BY 1")
    spread = ", ".join(f"{g['source_type']} {g['n']}" for g in groups)
    emit("M14", "end_to_end", checks["m14"][0] / total, total, "db/validation.sql (m14) on db/punjab_agri.db",
         f"{checks['m14'][0]}/{total} rows have every mandatory field or are coded missing ({spread})")
    emit("M15", "end_to_end", checks["m15"][0] / total, total, "db/validation.sql (m15)",
         f"{checks['m15'][0]}/{total} rows pass unit, LGD, period and range rules")
    emit("M16", "end_to_end", checks["m16"][0] / total, total, "db/validation.sql (m16)",
         f"{checks['m16'][0]} rows share a natural key")


def main() -> int:
    if not os.path.exists(DB):
        print("db/punjab_agri.db is missing. Run `python run.py` first.", file=sys.stderr)
        return 1
    sources()
    details["contamination"] = contamination()
    clean = not details["contamination"]["overlap_by_hash"]
    field_f1(clean)
    provenance_metrics()
    emit("M5", "surprise", None, 3, "python run.py --input <file>",
         "measured live on the instructor's 3 unseen items; cannot be computed in advance")
    end_to_end()
    automation()
    database()

    order = list(TARGETS) + ["TELEM_1", "TELEM_3"]
    rows.sort(key=lambda r: (order.index(r["metric_id"]), r["scope"] == "end_to_end"))
    with open("eval/phase2_metrics.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    with open("eval/results.json", "w", encoding="utf-8") as handle:
        json.dump(details, handle, indent=2, ensure_ascii=False, default=str)

    print(f"{'metric':<8}{'scope':<24}{'value':>8}{'floor':>7}{'target':>8}  status")
    for row in rows:
        value, floor, target = row["value"], float(row["floor"]), float(row["target"])
        if value == "" or row["metric_id"] in ("M18",) or row["metric_id"].startswith("TELEM"):
            status = "not measured here" if value == "" else "reported"
        else:
            met = value <= target if floor > target else value >= target
            status = "target met" if met else ("below floor" if (value > floor if floor > target else value <= floor) else "partial")
        print(f"{row['metric_id']:<8}{row['scope']:<24}{str(value):>8}{floor:>7}{target:>8}  {status}")
    c = details["contamination"]
    print(f"\ncontamination: {len(c['overlap_by_hash'])} cases overlap training data by hash, {len(c['overlap_by_page'])} by source page")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
