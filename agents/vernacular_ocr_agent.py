from pathlib import Path
import os
import re
try:  # torch/transformers are optional: without them the glossary fallback is used
    import torch
    from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
except ImportError:
    torch = None
    AutoTokenizer = AutoModelForSeq2SeqLM = None

# Silence LangSmith 401 errors if no API key is configured
if not os.environ.get("LANGCHAIN_API_KEY") and not os.environ.get("LANGSMITH_API_KEY"):
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["LANGSMITH_TRACING"] = "false"

try:
    from langsmith import traceable
except ImportError:
    def traceable(*args, **kwargs):
        def decorator(fn):
            return fn
        return decorator if args and callable(args[0]) else decorator


# Offline PAU Gurmukhi -> English glossary fallback if network/cache is unavailable
GURMUKHI_AGRI_GLOSSARY = {
    "ਪੰਜਾਬ ਖੇਤੀਬਾੜੀ ਯੂਨੀਵਰਸਿਟੀ": "Punjab Agricultural University (PAU)",
    "ਲੁਧਿਆਣਾ": "Ludhiana",
    "ਅੰਮ੍ਰਿਤਸਰ": "Amritsar",
    "ਬਠਿੰਡਾ": "Bathinda",
    "ਪਟਿਆਲਾ": "Patiala",
    "ਸੰਗਰੂਰ": "Sangrur",
    "ਜਲੰਧਰ": "Jalandhar",
    "ਗੁਰਦਾਸਪੁਰ": "Gurdaspur",
    "ਹੁਸ਼ਿਆਰਪੁਰ": "Hoshiarpur",
    "ਫ਼ਿਰੋਜ਼ਪੁਰ": "Firozpur",
    "ਫ਼ਰੀਦਕੋਟ": "Faridkot",
    "ਮਾਨਸਾ": "Mansa",
    "ਮੋਗਾ": "Moga",
    "ਬਰਨਾਲਾ": "Barnala",
    "ਕਣਕ": "Wheat",
    "ਝੋਨਾ": "Rice (Paddy)",
    "ਬਾਸਮਤੀ": "Basmati Rice",
    "ਮੱਕੀ": "Maize",
    "ਨਰਮਾ": "Cotton",
    "ਕਪਾਹ": "Cotton",
    "ਗੰਨਾ": "Sugarcane",
    "ਸਰ੍ਹੋਂ": "Rapeseed & Mustard",
    "ਛੋਲੇ": "Gram",
    "ਮੂੰਗੀ": "Summer Moong",
    "ਮਾਂਹ": "Summer Mash",
    "ਜੌਂ": "Barley",
    "ਚਾਰਾ": "Fodder",
    "ਕਿਸਮ": "Variety",
    "ਉੱਨਤ ਕਿਸਮਾਂ": "Improved Varieties",
    "ਝਾੜ": "Average Yield",
    "ਕੁਇੰਟਲ ਪ੍ਰਤੀ ਏਕੜ": "quintal/acre",
    "ਕੁਇੰਟਲ": "quintal",
    "ਪ੍ਰਤੀ ਏਕੜ": "per acre",
    "ਏਕੜ": "acre",
    "ਕਿਲੋ": "kg",
    "ਗ੍ਰਾਮ": "g",
    "ਬੀਜ ਦੀ ਮਾਤਰਾ": "Seed Rate",
    "ਬੀਜ": "Seed",
    "ਬਿਜਾਈ": "Sowing",
    "ਖਾਦ": "Fertilizer",
    "ਯੂਰੀਆ": "Urea",
    "ਡੀ.ਏ.ਪੀ.": "DAP",
    "ਸਿੰਗਲ ਸੁਪਰ ਫਾਸਫੇਟ": "Single Superphosphate (SSP)",
    "ਪੋਟਾਸ਼": "Muriate of Potash (MOP)",
    "ਜ਼ਿੰਕ ਸਲਫੇਟ": "Zinc Sulphate",
    "ਸਿੰਚਾਈ": "Irrigation",
    "ਪਾਣੀ": "Water",
    "ਨਦੀਨ": "Weed Control",
    "ਕੀੜੇ": "Insect Pests",
    "ਬਿਮਾਰੀਆਂ": "Diseases",
    "ਪੀਲੀ ਕੁੰਗੀ": "Yellow Rust",
    "ਮੌਸਮ": "Weather",
    "ਤਾਪਮਾਨ": "Temperature",
    "ਮੀਂਹ": "Rainfall",
    "ਸਲਾਹ": "Agronomic Advisory",
    "ਕਿਸਾਨ": "Farmer",
}

GURMUKHI_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")


class GurmukhiTranslator:
    """
    Translates Gurmukhi Punjabi (`pan_Guru`) to English (`eng_Latn`) using
    `facebook/nllb-200-distilled-600M` (100% native `transformers`, no `IndicTransToolkit`
    or `transformers.onnx` dependencies).
    """
    def __init__(
        self,
        model_path: str = "facebook/nllb-200-distilled-600M",
        batch_size: int = 8,
    ):
        self.batch_size = batch_size
        self.backend = "nllb_200"
        self.tokenizer = None
        self.model = None
        self.eng_token_id = None
        if torch is None:
            print("  [Translator Fallback] torch is not installed; using the offline Gurmukhi-to-English glossary.")
            self.device = "cpu"
            self.backend = "glossary_fallback"
            return
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        # If caller passed the old IndicTrans2 default path, switch automatically to NLLB-200
        if "indictrans" in str(model_path).lower():
            model_path = "facebook/nllb-200-distilled-600M"

        project_root = Path(__file__).resolve().parent
        if project_root.name == "agents":
            project_root = project_root.parent

        local_dir = project_root / "models" / "nllb-200-distilled-600M"
        target_model = str(local_dir) if local_dir.exists() else model_path
        torch_dtype = torch.float16 if self.device == "cuda" else torch.float32

        print(f"Loading Punjabi->English Translator ({target_model}) on {self.device}...")

        loaded = False
        for local_only in (True, False):
            try:
                self.tokenizer = AutoTokenizer.from_pretrained(
                    target_model,
                    src_lang="pan_Guru",
                    local_files_only=local_only,
                )
                self.model = AutoModelForSeq2SeqLM.from_pretrained(
                    target_model,
                    dtype=torch_dtype,
                    low_cpu_mem_usage=True,
                    local_files_only=local_only,
                ).to(self.device)
                self.model.eval()
                self.eng_token_id = self.tokenizer.convert_tokens_to_ids("eng_Latn")
                loaded = True
                print(f"NLLB-200 Translator loaded successfully (cached={local_only}).")
                break
            except Exception:
                continue

        if not loaded:
            print("  [Translator Fallback] Using Offline PAU Gurmukhi-to-English Agronomic Glossary.")
            self.backend = "glossary_fallback"

    def _translate_glossary_fallback(self, text: str) -> str:
        out = text.translate(GURMUKHI_DIGITS)
        for punjabi_term, eng_term in sorted(GURMUKHI_AGRI_GLOSSARY.items(), key=lambda x: len(x[0]), reverse=True):
            out = out.replace(punjabi_term, f" {eng_term} ")
        out = re.sub(r"[\u0A00-\u0A7F]+", " ", out)
        out = re.sub(r"\s+", " ", out).strip()
        return out if out else "PAU Punjabi Agricultural Bulletin Section"

    @traceable(run_type="tool", name="NLLB_Gurmukhi_Translate_Batch")
    def translate_batch(self, texts):
        """
        Translate multiple Punjabi text segments while preserving input order.
        """
        if not texts:
            return []

        results = [""] * len(texts)

        valid_items = [
            (index, text.strip())
            for index, text in enumerate(texts)
            if isinstance(text, str) and text.strip()
        ]

        if not valid_items:
            return results

        if self.backend == "glossary_fallback":
            for index, text in valid_items:
                results[index] = self._translate_glossary_fallback(text)
            return results

        for start in range(0, len(valid_items), self.batch_size):
            batch_items = valid_items[start : start + self.batch_size]
            indices = [item[0] for item in batch_items]
            batch_texts = [item[1] for item in batch_items]

            try:
                translations = self._translate_batch_internal(batch_texts)
            except Exception as error:
                print(f"Batch translation failed ({error}). Retrying items individually...")
                translations = []
                for text in batch_texts:
                    try:
                        result = self._translate_batch_internal([text])
                        translations.append(result[0])
                    except Exception:
                        translations.append(self._translate_glossary_fallback(text))

            for index, translation in zip(indices, translations):
                results[index] = translation

        return results

    def _translate_batch_internal(self, texts):
        """Run one batch through the NLLB-200 tokenizer and translation model."""
        self.tokenizer.src_lang = "pan_Guru"
        inputs = self.tokenizer(
            texts,
            truncation=True,
            padding=True,
            return_tensors="pt",
            max_length=256,
        )
        inputs = {key: value.to(self.device) for key, value in inputs.items()}

        with torch.inference_mode():
            generated_tokens = self.model.generate(
                **inputs,
                forced_bos_token_id=self.eng_token_id,
                num_beams=1,
            )

        return self.tokenizer.batch_decode(
            generated_tokens,
            skip_special_tokens=True,
        )

    @traceable(run_type="tool", name="NLLB_Gurmukhi_Translate_Single")
    def translate(self, text):
        """Compatibility with existing code that translates one string."""
        if not text or not text.strip():
            return ""
        return self.translate_batch([text])[0]


if __name__ == "__main__":
    translator = GurmukhiTranslator(batch_size=4)
    test_sentences = [
        "ਅੱਜ ਮੌਸਮ ਸਾਫ਼ ਰਹੇਗਾ।",
        "ਕਿਸਾਨਾਂ ਨੂੰ ਫਸਲਾਂ ਦੀ ਸਿੰਚਾਈ ਸਮੇਂ ਸਿਰ ਕਰਨੀ ਚਾਹੀਦੀ ਹੈ।",
        "ਅਗਲੇ ਦਿਨਾਂ ਵਿੱਚ ਹਲਕੀ ਬਾਰਿਸ਼ ਹੋਣ ਦੀ ਸੰਭਾਵਨਾ ਹੈ।",
    ]
    translations = translator.translate_batch(test_sentences)
    for original, translated in zip(test_sentences, translations):
        print("\nPunjabi:", original)
        print("English:", translated)
        print("-" * 50)