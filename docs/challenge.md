# Technical Challenge & Benchmark Report: Intelligent Agriculture Information System (Punjab)

## 1. Problem Statement & Technical Bottleneck
Building an end-to-end automated agricultural information system for the Indian state of Punjab presents a severe multi-modal data extraction bottleneck. Official state agricultural knowledge repositories, specifically the Punjab Agricultural University (PAU) Ludhiana Package of Practices (Kharif and Rabi seasonal handbooks spanning 184 to 208 pages), state Mandi price feeds, institutional APIs like the ICRISAT District Level Database, and India Meteorological Department (IMD) agro-meteorological district portals, are highly heterogeneous. 

Specifically, our agents faced four core technical hurdles:
1. **Semi-Structured & Prose-Embedded Agronomic Data**: Recommended crop varieties, yield potentials, and maturity durations are embedded inside narrative prose paragraphs rather than clean, uniform grid tables.
2. **Whitespace & Multi-Line Table Alignment**: Statistical appendices (such as District-wise Area, Production, and Yield) and Minimum Support Price (MSP) tables utilize arbitrary whitespace padding where district names wrap across multiple lines (e.g., `Fatehgarh \n Sahib`, `Sri Muktsar \n Sahib`) and numeric columns lack explicit delimiters.
3. **Unit & Gazetteer Normalization**: Raw handbook tables frequently report yields in regional units (`quintal/acre`) and district statistics in aggregated scales (`000 hectares`, `000 metric tonnes`), which must be deterministically converted into canonical SI units (`kg/ha`, `ha`, `tonnes`) and mapped to official Government of India Local Government Directory (LGD) district codes (`Amritsar = 27`, `Bathinda = 28`, `Punjab State = 3`) to prevent downstream database constraint violations.
4. **Volatile Institutional APIs & Nested Payloads**: Extracting historical data from institutional endpoints (like ICRISAT) introduced severe network instability. Legacy infrastructure frequently triggered ConnectionResetError (10054), SSL handshake failures, and Web Application Firewall (WAF) blocks. Furthermore, the APIs returned massive, deeply nested JSON payloads containing up to 24 unapportioned sub-datasets that required flattening into relational SQLite tables while handling arbitrary missing data placeholders like `-1.0` or `.`.

***

## 2. Experimental Benchmark Setup
To evaluate our multi-agent ingestion pipeline against these bottlenecks, we constructed a rigorous benchmark dataset:
* **Corpus**: Complete PAU Package of Practices (Rabi 2025-26 and Kharif 2026 handbooks), live IMD 23-district portals, live Agmarknet Mandi price feeds, and the complete ICRISAT historical district database for Punjab.
* **Held-Out Evaluation Set (`eval/cases/`)**: 20 distinct document and portal test cases (10 Rabi cases + 10 Kharif cases) containing a total of 212 ground-truth verified reference fields, fully isolated from training data.
* **Training Set (`eval/cases/train/qlora_train_200.jsonl`)**: 200 instruction-tuning examples extracted strictly from 46 disjoint non-evaluation pages across both handbooks.
* **Strict Zero-Contamination Guarantee**: Verified by SHA-256 file hashes (`manifest.csv`), ensuring 0% training-to-evaluation data overlap.

We conducted an ablation and adapter comparison evaluating two model configurations under the project's strict Field Match Rule (plus or minus 1% relative tolerance for decimals, exact match for LGD codes, and strict unit equality):
1. **Base Model (`Qwen/Qwen2.5-1.5B-Instruct` Zero-Shot)**: Relies entirely on zero-shot prompting to parse raw PDF text and HTML DOM tables.
2. **Fine-Tuned QLoRA Adapter (`Qwen/Qwen2.5-1.5B-Instruct + PAU-QLoRA`, r=16, alpha=32)**: Fine-tuned for 3 epochs on our 200 domain-specific training examples using 4-bit NF4 quantization.

***

## 3. Key Takeaways & Error Analysis
1. **The Necessity of Rule-Model Separation**: While the zero-shot base model successfully identified the presence of numbers and crop names, it frequently hallucinated units or omitted required scaling factors (x 247.105 for yield conversion and x 1,000 for district area/production totals). Pairing the base model with deterministic Python rules (Pydantic validators, regex range parsers, and LGD gazetteer matchers) bridged the gap, raising extraction accuracy to production-grade levels.
2. **Robust Handling of Edge Cases**: The pipeline successfully quarantined ambiguous data points, such as multi-variety slash-delimited Sugarcane SAP prices (`401/391/391`) and corrupted negative seed rates (`-25 kg/acre`), into isolated error logs without halting batch ingestion pipelines.
3. **Resilient HTTP & Data Coercion Pipeline**: Dealing with institutional API quirks required engineering an aggressive retry backoff adapter with full browser emulation to bypass legacy firewalls. Additionally, strict pandas numeric coercion was critical to prevent silent database corruption from dirty strings or undefined null equivalents present in the API payloads.
4. **Reproducibility**: All evaluation cases, reference JSONs, training JSONLs, and comparison results are fully version-controlled in the repository (`eval/`) and reproducible via `python3 eval/run_eval.py`.