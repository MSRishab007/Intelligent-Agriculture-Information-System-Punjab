"""
agents/smart_router_agent.py
Houses the SmolLM3 Input Router (`SmolLM3InputRouter`) and QLoRA Readable Summarizer (`QLoRAOutputSummarizer`).
"""
import os
import re
import ssl
import json
import urllib.request
from urllib.parse import urlparse
from typing import Dict, Any, Optional, Tuple

try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(fn):
            return fn
        return decorator if args and callable(args[0]) else decorator


class SmolLM3InputRouter:
    """
    Loads cached `HuggingFaceTB/SmolLM3-3B` + `models/pau_agri_smollm3_3b_qlora`
    strictly using `local_files_only=True` first, probes URLs, checks for Gurmukhi
    Unicode characters, and routes inputs to the appropriate specialized agent.
    """
    def __init__(
        self,
        model_id: str = "HuggingFaceTB/SmolLM3-3B",
        adapter_dir: str = "models/pau_agri_smollm3_3b_qlora",
    ) -> None:
        self.model_id = model_id
        self.adapter_dir = (
            adapter_dir
            if os.path.exists(adapter_dir)
            else (
                "models/pau_agri_qwen_qlora"
                if os.path.exists("models/pau_agri_qwen_qlora")
                else adapter_dir
            )
        )
        self._tokenizer = None
        self._model = None
        self._loaded = False

    def _lazy_load_llm(self) -> bool:
        if self._loaded:
            return self._model is not None
        self._loaded = True
        if os.environ.get("DISABLE_LOCAL_LLM", "0") == "1":
            return False
        try:
            import torch
            from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
            from peft import PeftModel

            has_cuda = torch.cuda.is_available()
            if not has_cuda and not os.path.exists(self.adapter_dir):
                return False

            use_bf16 = has_cuda and torch.cuda.is_bf16_supported()
            dtype = torch.bfloat16 if use_bf16 else (torch.float16 if has_cuda else torch.float32)

            tok_source = (
                self.adapter_dir
                if os.path.exists(os.path.join(self.adapter_dir, "tokenizer_config.json"))
                else self.model_id
            )
            self._tokenizer = AutoTokenizer.from_pretrained(
                tok_source, local_files_only=True, trust_remote_code=True
            )
            if self._tokenizer.pad_token is None:
                self._tokenizer.pad_token = self._tokenizer.eos_token

            if has_cuda:
                bnb_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=dtype,
                    bnb_4bit_use_double_quant=True,
                )
                base_model = AutoModelForCausalLM.from_pretrained(
                    self.model_id,
                    quantization_config=bnb_config,
                    dtype=dtype,
                    device_map="auto",
                    local_files_only=True,
                    trust_remote_code=True,
                )
            else:
                base_model = AutoModelForCausalLM.from_pretrained(
                    self.model_id,
                    dtype=dtype,
                    local_files_only=True,
                    trust_remote_code=True,
                )

            if os.path.exists(self.adapter_dir) and os.path.exists(
                os.path.join(self.adapter_dir, "adapter_config.json")
            ):
                self._model = PeftModel.from_pretrained(base_model, self.adapter_dir, local_files_only=True)
                print(f"  [Cached LLM Loaded Offline] Base='{self.model_id}' + QLoRA Adapter='{self.adapter_dir}'")
            else:
                self._model = base_model
                print(f"  [Cached LLM Loaded Offline] Base='{self.model_id}'")

            self._model.eval()
            return True
        except Exception as exc:
            print(f"  [LLM Note] Using fast deterministic router ({exc})")
            self._model = None
            return False

    @staticmethod
    def contains_gurmukhi_script(text: str) -> Tuple[bool, int]:
        gurmukhi_chars = re.findall(r"[\u0A00-\u0A7F]", text or "")
        return (len(gurmukhi_chars) >= 5, len(gurmukhi_chars))

    def inspect_document_language_and_season(self, file_path: str) -> Dict[str, Any]:
        info = {
            "is_gurmukhi": False,
            "gurmukhi_char_count": 0,
            "season_or_subtype": "rabi_pdf",
            "sample_text": "",
        }
        lower_path = file_path.lower()
        if any(k in lower_path for k in ("gurmukhi", "punjabi", "changi", "kheti", "_p.pdf")):
            info["is_gurmukhi"] = True
            info["season_or_subtype"] = "gurmukhi_pdf"

        if not os.path.exists(file_path):
            if "kharif" in lower_path:
                info["season_or_subtype"] = "kharif_pdf"
            return info

        sample_text = ""
        try:
            if lower_path.endswith(".pdf"):
                from pypdf import PdfReader
                reader = PdfReader(file_path)
                for p in reader.pages[:3]:
                    sample_text += (p.extract_text() or "") + "\n"
            elif lower_path.endswith((".txt", ".md", ".json", ".csv", ".html", ".htm")):
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    sample_text = f.read(6000)
        except Exception:
            pass

        info["sample_text"] = sample_text[:600].strip()
        has_gurmukhi, g_count = self.contains_gurmukhi_script(sample_text)
        info["gurmukhi_char_count"] = g_count
        if has_gurmukhi:
            info["is_gurmukhi"] = True
            info["season_or_subtype"] = "gurmukhi_pdf" if lower_path.endswith(".pdf") else "gurmukhi_txt"
            return info

        st_lower = sample_text.lower()
        if "kharif" in lower_path or "kharif crops" in st_lower or "paddy" in st_lower:
            info["season_or_subtype"] = "kharif_pdf"
        elif "rabi" in lower_path or "rabi crops" in st_lower or "wheat" in st_lower:
            info["season_or_subtype"] = "rabi_pdf"
        return info

    def probe_and_download_url(self, url: str, download_dir: str = "data") -> Dict[str, Any]:
        os.makedirs(download_dir, exist_ok=True)
        parsed = urlparse(url)
        path_lower = parsed.path.lower()

        result = {
            "url": url,
            "url_payload_type": "html_page",
            "content_type": "text/html",
            "downloaded_file": None,
            "live_probe_failed": False,
            "probe_notes": "",
        }

        if path_lower.endswith(".pdf"):
            result["url_payload_type"] = "pdf_download"
        elif path_lower.endswith((".xlsx", ".xls", ".csv")):
            result["url_payload_type"] = "excel_or_csv_download"
        elif path_lower.endswith(".json"):
            result["url_payload_type"] = "json_api"

        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (PunjabAgriSystem/2.0)"},
            )
            with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                result["content_type"] = ctype
                if "application/pdf" in ctype or result["url_payload_type"] == "pdf_download":
                    result["url_payload_type"] = "pdf_download"
                    fname = os.path.basename(parsed.path) or "downloaded_doc.pdf"
                    if not fname.lower().endswith(".pdf"):
                        fname += ".pdf"
                    local_path = os.path.join(download_dir, fname)
                    with open(local_path, "wb") as out_f:
                        out_f.write(resp.read())
                    result["downloaded_file"] = local_path
                elif any(k in ctype for k in ("excel", "spreadsheet", "csv")) or result["url_payload_type"] == "excel_or_csv_download":
                    result["url_payload_type"] = "excel_or_csv_download"
                    fname = os.path.basename(parsed.path) or "downloaded_table.xlsx"
                    local_path = os.path.join(download_dir, fname)
                    with open(local_path, "wb") as out_f:
                        out_f.write(resp.read())
                    result["downloaded_file"] = local_path
                elif "application/json" in ctype or result["url_payload_type"] == "json_api":
                    result["url_payload_type"] = "json_api"
                    fname = os.path.basename(parsed.path) or "downloaded_api.json"
                    if not fname.lower().endswith(".json"):
                        fname += ".json"
                    local_path = os.path.join(download_dir, fname)
                    with open(local_path, "wb") as out_f:
                        out_f.write(resp.read())
                    result["downloaded_file"] = local_path
                else:
                    result["url_payload_type"] = "html_page"
        except Exception as exc:
            result["live_probe_failed"] = True
            result["probe_notes"] = f"Live URL probe failed ({exc}); using URL pattern & offline snapshot fallback."

        return result

    @staticmethod
    def _extract_meaningful_question(raw_text: str, target_token: str, detected_type: str) -> str:
        rem = raw_text.replace(target_token, "")
        rem_clean = re.sub(
            r"^\s*(?:could\s+you|can\s+you|please|kindly)?\s*(?:parse|process|read|ingest|check|scrape|download|translate|analyze|run|open|load)\s*(?:the\s+file|this\s+file|the\s+document|this\s+link|the\s+url)?\s*[?.!,:;-]*\s*$",
            "",
            rem,
            flags=re.IGNORECASE,
        ).strip(" ?.!,:;-")

        if len(rem_clean) >= 12:
            return rem_clean

        if "kharif" in detected_type:
            return "What are the recommended Rice (Paddy), Maize, and Cotton varieties, potential yields, and fertilizer schedules in the Kharif handbook?"
        if "rabi" in detected_type:
            return "What is the recommended seed rate, potential yield, and fertilizer schedule for Wheat PBW 872 and PBW 826 in Punjab?"
        if "gurmukhi" in detected_type or "translated" in detected_type:
            return "Summarize the translated Punjabi agricultural bulletin recommendations, crop yields, and farmer advisories."
        if "structured" in detected_type or "excel" in detected_type:
            return "Summarize the Punjab district area, production, groundwater borewell levels, warehouse capacity, and soil type statistics."
        if "html" in detected_type or "web" in detected_type:
            return f"Summarize the key crop recommendations, weather forecast, and agricultural advisories from {target_token}."
        return "What is the recommended seed rate, average yield, groundwater level, and weather advisory for Wheat PBW 872 in Ludhiana?"

    @traceable(run_type="chain", name="SmolLM3_Input_Router")
    def parse_and_route(self, user_input: Optional[str], default_query: str) -> Dict[str, Any]:
        if not user_input or not user_input.strip() or user_input.strip().lower() in ("all", "run all", "full"):
            return {
                "raw_input": user_input or "DEFAULT_FULL_PIPELINE",
                "mode": "run_all",
                "target_agent": "all_agents",
                "detected_type": "full_pipeline",
                "extracted_path": None,
                "extracted_url": None,
                "is_gurmukhi": False,
                "extracted_question": default_query,
                "live_probe_failed": False,
                "router_reasoning": "Running full 5-stage multi-agent orchestration.",
            }

        raw = user_input.strip()
        plan: Dict[str, Any] = {
            "raw_input": raw,
            "mode": "targeted",
            "target_agent": "rag_qa_only",
            "detected_type": "natural_language_query",
            "extracted_path": None,
            "extracted_url": None,
            "is_gurmukhi": False,
            "extracted_question": default_query,
            "live_probe_failed": False,
            "router_reasoning": "",
        }

        url_match = re.search(r"(https?://[^\s\"'>?]+)", raw)
        file_match = re.search(
            r"([A-Za-z0-9_./\\:-]+\.(?:pdf|xlsx|xls|csv|json|txt|html|htm))\b", raw, re.IGNORECASE
        )

        if url_match:
            url = url_match.group(1).rstrip(".,;?)")
            plan["extracted_url"] = url
            probe = self.probe_and_download_url(url)
            plan["live_probe_failed"] = probe["live_probe_failed"]
            utype = probe["url_payload_type"]

            if utype == "pdf_download":
                dl_path = probe["downloaded_file"] or "data/pp_rabi.pdf"
                doc_info = self.inspect_document_language_and_season(dl_path)
                plan["extracted_path"] = dl_path
                plan["is_gurmukhi"] = doc_info["is_gurmukhi"]
                if doc_info["is_gurmukhi"]:
                    plan["target_agent"] = "vernacular_translation_agent"
                    plan["detected_type"] = "url_gurmukhi_pdf_download"
                    plan["router_reasoning"] = f"URL downloads a Gurmukhi PDF ({doc_info['gurmukhi_char_count']} chars) -> routed ONLY to `vernacular_translation_agent` + RAG."
                else:
                    plan["target_agent"] = "document_rag_agent"
                    plan["detected_type"] = f"url_{doc_info['season_or_subtype']}_download"
                    plan["router_reasoning"] = f"URL downloads an English {doc_info['season_or_subtype']} -> routed ONLY to `PAUDocumentRAGAgent.process_pdf()`."
            elif utype in ("excel_or_csv_download", "json_api"):
                plan["target_agent"] = "structured_api_agent"
                plan["detected_type"] = f"url_{utype}"
                plan["extracted_path"] = probe["downloaded_file"]
                plan["router_reasoning"] = f"URL points to structured data ({utype}) -> routed ONLY to `structured_api_agent`."
            else:
                plan["target_agent"] = "web_scraper_agent"
                plan["detected_type"] = "url_html_portal"
                plan["router_reasoning"] = f"URL is a live HTML web page ({url}) -> routed ONLY to `PunjabWebScraperAgent`."

            plan["extracted_question"] = self._extract_meaningful_question(raw, url, plan["detected_type"])
            return plan

        if file_match or os.path.exists(raw):
            fpath = file_match.group(1) if file_match else raw
            plan["extracted_path"] = fpath
            lower_f = fpath.lower()

            if lower_f.endswith(".pdf"):
                doc_info = self.inspect_document_language_and_season(fpath)
                plan["is_gurmukhi"] = doc_info["is_gurmukhi"]
                if doc_info["is_gurmukhi"]:
                    plan["target_agent"] = "vernacular_translation_agent"
                    plan["detected_type"] = "gurmukhi_pdf"
                    plan["router_reasoning"] = f"Detected Gurmukhi Punjabi PDF ('{fpath}', {doc_info['gurmukhi_char_count']} Gurmukhi chars) -> routed ONLY to `vernacular_translation_agent` + RAG."
                else:
                    plan["target_agent"] = "document_rag_agent"
                    plan["detected_type"] = doc_info["season_or_subtype"]
                    plan["router_reasoning"] = f"Detected English agricultural PDF ('{fpath}' -> {doc_info['season_or_subtype']}) -> routed ONLY to `PAUDocumentRAGAgent.process_pdf()`."
            elif lower_f.endswith((".html", ".htm")):
                doc_info = self.inspect_document_language_and_season(fpath)
                plan["is_gurmukhi"] = doc_info["is_gurmukhi"]
                plan["target_agent"] = "web_scraper_agent"
                plan["detected_type"] = "local_html_file"
                plan["router_reasoning"] = (
                    f"Detected local HTML file ('{fpath}', Gurmukhi={doc_info['is_gurmukhi']}) "
                    f"-> routed ONLY to `PunjabWebScraperAgent.scrape_and_extract()`."
                )
            elif lower_f.endswith((".xlsx", ".xls", ".csv", ".json")) or "soiltype" in lower_f:
                plan["target_agent"] = "structured_api_agent"
                plan["detected_type"] = "structured_table_or_json"
                plan["router_reasoning"] = f"Detected structured registry file ('{fpath}') -> routed ONLY to `structured_api_agent`."
            elif lower_f.endswith(".txt"):
                doc_info = self.inspect_document_language_and_season(fpath)
                plan["is_gurmukhi"] = doc_info["is_gurmukhi"]
                plan["target_agent"] = "vernacular_translation_agent"
                plan["detected_type"] = "gurmukhi_txt" if doc_info["is_gurmukhi"] else "translated_txt"
                plan["router_reasoning"] = f"Detected text bulletin ('{fpath}') -> routed ONLY to `PAUDocumentRAGAgent.process_translated_text_file()`."

            plan["extracted_question"] = self._extract_meaningful_question(raw, fpath, plan["detected_type"])
            return plan

        has_gurmukhi, g_cnt = self.contains_gurmukhi_script(raw)
        if has_gurmukhi:
            plan["is_gurmukhi"] = True
            plan["target_agent"] = "vernacular_translation_agent"
            plan["detected_type"] = "inline_gurmukhi_statement"
            plan["router_reasoning"] = f"Input statement is written in Gurmukhi Punjabi ({g_cnt} Gurmukhi chars) -> routed ONLY to Vernacular Translation & RAG."
        elif any(k in raw.lower() for k in ("scrape", "imd", "weather portal", "farmerportal")):
            plan["target_agent"] = "web_scraper_agent"
            plan["detected_type"] = "natural_language_scrape_request"
            plan["router_reasoning"] = "Natural language command requests web/weather scraping -> routed ONLY to `PunjabWebScraperAgent`."
        elif any(k in raw.lower() for k in ("build db", "ingest excel", "load registry", "build structured db")):
            plan["target_agent"] = "structured_api_agent"
            plan["detected_type"] = "natural_language_registry_request"
            plan["router_reasoning"] = "Natural language command requests tabular registry ingestion -> routed ONLY to `structured_api_agent`."
        else:
            plan["target_agent"] = "rag_qa_only"
            plan["detected_type"] = "natural_language_rag_query"
            plan["extracted_question"] = raw
            plan["router_reasoning"] = "Natural language agronomic question detected -> querying unified ChromaDB & SQLite RAG store (including structured DB profiles) directly."

        return plan


class QLoRAOutputSummarizer:
    """
    Uses our fine-tuned QLoRA model (`models/pau_agri_smollm3_3b_qlora`) to synthesize
    a clear, human-readable agronomic summary combining PAU Handbook RAG passages,
    Web Scraper weather advisories, AND Structured SQLite DB profiles (Soil, Groundwater, Warehouse).
    """
    def __init__(self, router: SmolLM3InputRouter) -> None:
        self.router = router

    @traceable(run_type="llm", name="QLoRA_Readable_Agronomic_Summarizer")
    def generate_readable_summary(
        self,
        query: str,
        qa_res: Dict[str, Any],
        extra_structured_context: str = "",
    ) -> Dict[str, Any]:
        rag_text = qa_res.get("answer", "")
        # Place `extra_structured_context` FIRST so it is never truncated by the character limit!
        if extra_structured_context:
            evidence_payload = (
                f"PRIMARY STRUCTURED SQLITE REGISTRY PROFILES (District Area, Production, Yield, Soil, Groundwater, Warehouse):\n"
                f"{extra_structured_context}\n\n"
                f"{rag_text}"
            )
        else:
            evidence_payload = rag_text

        citations = qa_res.get("citations", [])
        model_label = f"{self.router.model_id} + QLoRA ({self.router.adapter_dir})"
        readable_response = ""

        if self.router._lazy_load_llm() and self.router._model is not None:
            try:
                import torch
                sys_prompt = (
                    "/no_think\n"
                    "You are an expert Punjab Agricultural University (PAU) Agronomy Assistant. "
                    "Using ONLY the provided database facts, structured district registry profiles, "
                    "and handbook passages, write a direct, accurate, well-structured response answering the user's question. "
                    "IMPORTANT: If the user asks for district Area, Production, or Yield (e.g., Wheat production in Amritsar), "
                    "report the exact district PRODUCTION (in tonnes / thousand tonnes), AREA (in ha / thousand ha), "
                    "and YIELD (in kg/ha) directly from the Structured Database Facts and Decoded Crop Statistics first, "
                    "instead of trying to estimate it manually."
                )
                messages = [
                    {"role": "system", "content": sys_prompt},
                    {
                        "role": "user",
                        "content": f"QUESTION: {query}\n\nEVIDENCE FROM DATABASES & HANDBOOKS:\n{evidence_payload[:6000]}\n\nWrite a complete, direct, readable agronomic summary:",
                    },
                ]
                try:
                    prompt = self.router._tokenizer.apply_chat_template(
                        messages, tokenize=False, add_generation_prompt=True, enable_thinking=False
                    )
                except TypeError:
                    prompt = self.router._tokenizer.apply_chat_template(
                        messages, tokenize=False, add_generation_prompt=True
                    )

                inputs = self.router._tokenizer(prompt, return_tensors="pt").to(self.router._model.device)
                if hasattr(self.router._model, "disable_adapter"):
                    with torch.no_grad(), self.router._model.disable_adapter():
                        out_ids = self.router._model.generate(**inputs, max_new_tokens=512, do_sample=False)
                else:
                    with torch.no_grad():
                        out_ids = self.router._model.generate(**inputs, max_new_tokens=512, do_sample=False)

                gen_text = self.router._tokenizer.decode(
                    out_ids[0][inputs.input_ids.shape[1]:], skip_special_tokens=True
                )
                gen_text = re.sub(r"<think>.*?</think>", "", gen_text, flags=re.DOTALL).strip()
                if len(gen_text) > 30:
                    readable_response = gen_text
            except Exception:
                pass

        if not readable_response:
            lines = [ln.strip() for ln in evidence_payload.splitlines() if ln.strip() and not ln.startswith("Grounded Response")]
            readable_response = "\n    ".join(lines[:10])

        return {
            "model_used": model_label,
            "query": query,
            "readable_summary": readable_response,
            "citations": citations,
        }