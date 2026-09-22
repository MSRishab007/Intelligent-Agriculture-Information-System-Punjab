# Project Progress Log: Intelligent Agriculture Information System (Punjab)

**Course:** CS F/U 407: Artificial Intelligence

**State Allocated:** Punjab

**Repository:** [GitHub Link](https://github.com/MSRishab007/Intelligent-Agriculture-Information-System-Punjab)

**Team Members & Roles:**

* **Ashish Shetty (2025H1030064P)** **Source and Evaluation Lead:** Data discovery, benchmark setup, eval dataset creation, provenance validation, and error analysis.


* **Manmay Maheshwari (2025H1030049P)** **Data Engineering Lead:** Schema design, database architecture, scraper scripts, and dynamic payload parsing.


* **S Rishab (2025H1030066P)**  **Model Lead:** Agentic AI workflow, multi-modal layout OCR setup, Gurmukhi NLP pipeline, and fine-tuning strategy.

## 🌾 Data Sources Mapped to Crop Lifecycle Stages

To ensure comprehensive coverage of the Punjab agricultural ecosystem, our data pipelines are categorized by the critical stages of the crop lifecycle[cite: 7]:

### 1. Registries, Seed & Advisories (Pre-Sowing)
*Focus: Farmland registration, soil preparation, and seed planning.*
*   **Agri Stack (Govt of India):** [agristack.gov.in](https://agristack.gov.in/) — Foundational structural data housing the Farmer Registry and Crop Sown Registry[cite: 7].
*   **India Data Portal (Soil Health):** [indiadataportal.com/p/soil-health-card](https://indiadataportal.com/p/soil-health-card) — Village and district-level soil nutrient deficiency data for fertilizer advisories[cite: 7].
*   **Punjab GIS Portal:** [punjabgis.punjab.gov.in](https://punjabgis.punjab.gov.in:8085/GOP/AGRICULTURE/agriculture.jsp) — Geospatial mapping of agriculture zones and land use registries[cite: 7].

### 2. Production (Cultivation)
*Focus: Historical yield, acreage, and resource utilization.*
*   **ICRISAT District Level Database:** [data.icrisat.org/district-level-data](http://data.icrisat.org/district-level-data/) — Comprehensive district-wise crop areas, production totals, and yield[cite: 7].
*   **ICRISAT Additional Data (Irrigation):** [data.icrisat.org/dld/src/additional.html](http://data.icrisat.org/dld/src/additional.html) — Crop-specific irrigated areas and state fertilizer consumption[cite: 7].
*   **Kaggle (Punjab Crop Yield 2000-2020):** [kaggle.com/datasets/abdullah0a/crop-yield/data](https://www.kaggle.com/datasets/abdullah0a/crop-yield/data) — Granular production data cross-referenced with weather and soil types[cite: 7].

### 3. Monitoring (Growth & Maturation)
*Focus: Remote sensing, spatial tracking, and climate impacts.*
*   **PRSC Remote Sensing Bulletins:** [prsc.punjab.gov.in (Wheat 2025-26)](https://prsc.punjab.gov.in/Images/pdf/2025/Pb_Wheat_2025-2026.pdf) — Spatial mapping and crop condition monitoring using satellite imagery[cite: 7].

### 4. Logistics, Prices & Trades (Post-Harvest)
*Focus: Market arrivals, procurement logistics, and wholesale economics.*
*   **Agmarknet (Daily Prices & Arrivals):** [agmarknet.gov.in](https://agmarknet.gov.in/daily-price-and-arrival-report) — Station-level daily wholesale prices (min/max/modal) and mandi arrival logistics[cite: 7].
*   **Unified Portal for Agricultural Statistics (UPAg):** [dash.upag.gov.in/imc](https://dash.upag.gov.in/imc) — Macro-level time-series dashboards tracking trades, prices, and state-wide market arrivals[cite: 7].

# **Submissions**
### September 21

**Phase 1 Deliverables Code Freeze & Submission:**
* Updated and committed [Progress Log file](logs/Progress_logs.md) to GitHub.
* Uploaded final [Phase 1 CSV file](docs/Punjab-Phase-1-Submission.csv) to the submission portal.

