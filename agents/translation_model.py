from pathlib import Path

import torch
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from IndicTransToolkit.processor import IndicProcessor


class GurmukhiTranslator:
    def __init__(
        self,
        model_path="models/indictrans2-indic-en-dist-200M",
        batch_size=4,
    ):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.batch_size = batch_size

        # Resolve the default model path relative to the project directory.
        model_path = Path(model_path)
        if not model_path.is_absolute():
            model_path = Path.cwd() / model_path

        print(f"Loading IndicTrans2 on {self.device}...")
        print(f"Model path: {model_path}")

        self.tokenizer = AutoTokenizer.from_pretrained(
            str(model_path),
            trust_remote_code=True,
        )

        self.model = AutoModelForSeq2SeqLM.from_pretrained(
            str(model_path),
            trust_remote_code=True,
            low_cpu_mem_usage=True,
        )

        self.model.to(self.device)
        self.model.eval()

        self.processor = IndicProcessor(inference=True)

        print("IndicTrans2 loaded successfully.")

    def translate_batch(self, texts):
        """
        Translate multiple Punjabi text segments.

        The returned list preserves the input order.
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

        for start in range(0, len(valid_items), self.batch_size):
            batch_items = valid_items[
                start : start + self.batch_size
            ]

            indices = [item[0] for item in batch_items]
            batch_texts = [item[1] for item in batch_items]

            try:
                translations = self._translate_batch_internal(
                    batch_texts
                )

            except Exception as error:
                # Retry one by one if a batch fails, so a single
                # problematic segment does not discard the whole batch.
                print(
                    f"Batch translation failed ({error}). "
                    "Retrying items individually..."
                )

                translations = []

                for text in batch_texts:
                    try:
                        result = self._translate_batch_internal([text])
                        translations.append(result[0])
                    except Exception as item_error:
                        print(
                            f"Translation failed for one segment: "
                            f"{item_error}"
                        )
                        translations.append(
                            "[TRANSLATION ERROR] " + text
                        )

            for index, translation in zip(indices, translations):
                results[index] = translation

        return results

    def _translate_batch_internal(self, texts):
        """Run one batch through the tokenizer and translation model."""
        preprocessed = self.processor.preprocess_batch(
            texts,
            src_lang="pan_Guru",
            tgt_lang="eng_Latn",
        )

        inputs = self.tokenizer(
            preprocessed,
            truncation=True,
            padding=True,
            return_tensors="pt",
            max_length=256,
        )

        inputs = {
            key: value.to(self.device)
            for key, value in inputs.items()
        }

        with torch.inference_mode():
            generated_tokens = self.model.generate(
                **inputs,
                num_beams=1,
                max_new_tokens=192,
                num_return_sequences=1,
                use_cache=False,
            )

        decoded = self.tokenizer.batch_decode(
            generated_tokens,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=True,
        )

        return self.processor.postprocess_batch(
            decoded,
            lang="eng_Latn",
        )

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