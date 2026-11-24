# Agent card: `document_rag_agent`

**Owner:** Ashish Shetty · **Code:** `agents/document_rag_agent.py` · **Pipeline stage:** 2

## 1. Sources

| # | Source | Format | File | Output |
|---|---|---|---|---|
| S7 | PAU Package of Practices for Rabi Crops 2025-26 | PDF, 184 pages | `data/pp_rabi.pdf` | 708 records, 462 chunks |
| S8 | PAU Package of Practices for Kharif Crops 2026 | PDF, 208 pages | `data/pp_kharif.pdf` | 961 records, 536 chunks |
| – | Translated Punjabi bulletins from `vernacular_ocr_agent` | text | `data/translated_*_p.txt` | chunks in `db/translated_punjabi_rag.db` |

Both handbooks are downloaded from `pau.edu` when they are missing.

## 2. Responsibility, inputs and outputs

- Extracts variety yields, fertilizer schedules, minimum support prices and the 23-district area,
  production and yield appendix tables into `extracted_records`, each with
  `pdf_page=…;book_page=…;table=…;row=…`.
- Splits the prose into overlapping passages for retrieval (`rag_chunks`), keeping the page.
- Serves the passages used by the website chat, where BM25 retrieves them and SmolLM3-3B writes a
  streamed answer from them (retrieval-augmented generation).

**Input:** a PDF path, a translated text file or a question. **Output:** records, chunks and cited answers.

## 3. Models and tools

| Step | Tool | Decided by |
|---|---|---|
| Text and table layer | PyMuPDF / pdfplumber | Code |
| Known tables (MSP, fertilizer, district APY, varieties) | regex table parsers with page and row tracking | Code |
| Unit conversion | `1 qtl/acre = 247.105 kg/ha`, `'000 ha` and `'000 t` scaling | Code |
| Pages no parser recognises | SmolLM3-3B + PAU QLoRA adapter (r = 16, α = 32, 4-bit NF4) | Model |
| Retrieval | BM25 (`server/retrieval.py`); ChromaDB when its embedding model is available | Code |
| Written chat answer | SmolLM3-3B, streamed token by token from the retrieved passages | Model |

The adapter was trained by Ashish Shetty on 162 examples from pages outside the evaluation set
(`eval/train/train_qlora.py`); `eval/run_eval.py` confirms zero overlap by hash and by page.

## 4. Measured results

- Held-out evaluation, 20 pages, 212 reference fields: precision 1.00, recall 1.00, F1 1.00;
  211 of 212 reference values found verbatim on the cited page; provenance 25 of 25.
- Adapter vs base model on the same 20 pages: F1 0.00 to 0.68 on prose pages; the rule parsers keep
  F1 1.00 on the appendix tables, so the adapter is used for unseen layouts.
- Sample queries Q09 and Q14 (MSP and its source page) come from this agent's records.
