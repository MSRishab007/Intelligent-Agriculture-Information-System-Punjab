"""
llm.py - grounded answer generation for the website chat (the "generation" half of RAG).

The chat first retrieves: SQL rows from the unified store (query_agent) or BM25 passages from the
handbooks, bulletins, web pages and the visitor's uploads (retrieval.py). Those numbered sources are
then given to a language model, which writes a short answer citing them as [n]. The answer streams to
the browser below the quoted answer.

Backends (AGRI_LLM in .env):
  auto    (default) local model if torch + transformers are installed and DISABLE_LOCAL_LLM is not 1;
          otherwise an OpenAI-compatible server if AGRI_LLM_URL is set; otherwise off
  local   HuggingFace model in this process (AGRI_LLM_MODEL, default HuggingFaceTB/SmolLM3-3B)
  openai  any OpenAI-compatible /chat/completions server, e.g. Ollama (AGRI_LLM_URL=http://localhost:11434/v1)
  off     no generation; the chat shows only the quoted answer
"""

import json
import os
import threading
import time
import urllib.request
from typing import Any, Dict, Iterator, List, Optional

DEFAULT_LOCAL_MODEL = "HuggingFaceTB/SmolLM3-3B"
MAX_NEW_TOKENS = int(os.environ.get("AGRI_LLM_MAX_TOKENS", "350"))
CONTEXT_CHARS = int(os.environ.get("AGRI_LLM_CONTEXT_CHARS", "1200"))  # per source

SYSTEM_PROMPT = (
    "/no_think\n"
    "You answer questions about agriculture in Punjab, India, for farmers and extension workers. "
    "Use ONLY the numbered sources you are given. After every fact, cite its source number in square brackets, "
    "for example [2]. Copy numbers, units, years and variety names exactly as they appear in the sources. "
    "If the sources do not answer the question, say that in one sentence and do not guess. "
    "Write at most six sentences of plain English, with no headings and no lists."
)

_lock = threading.Lock()          # one generation at a time on a local model
_model = None
_tokenizer = None
_device: Optional[str] = None   # "cpu" or "cuda" once the local model is loaded
_load_error: Optional[str] = None


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _local_available() -> bool:
    if os.environ.get("DISABLE_LOCAL_LLM", "0") == "1":
        return False
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError:
        return False
    return True


def backend() -> str:
    choice = os.environ.get("AGRI_LLM", "auto").strip().lower()
    if choice in ("off", "local", "openai"):
        return choice
    if _local_available():
        return "local"
    if os.environ.get("AGRI_LLM_URL"):
        return "openai"
    return "off"


def model_name() -> str:
    if backend() == "openai":
        return os.environ.get("AGRI_LLM_MODEL", "qwen2.5:3b")
    return os.environ.get("AGRI_LLM_MODEL", DEFAULT_LOCAL_MODEL)


def enabled() -> bool:
    return backend() != "off"


def status() -> Dict[str, Any]:
    return {"backend": backend(), "model": model_name() if enabled() else None,
            "loaded": _model is not None if backend() == "local" else enabled(), "error": _load_error}


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------
def build_messages(question: str, context: List[Dict[str, Any]], computed: str = "") -> List[Dict[str, str]]:
    blocks = []
    for item in context:
        text = " ".join(str(item.get("text", "")).split())[:CONTEXT_CHARS]
        blocks.append(f"[{item['n']}] {item.get('source', '')} ({item.get('locator', '')})\n{text}")
    user = "Sources:\n\n" + "\n\n".join(blocks)
    if computed:
        user += f"\n\nResult of a database query over these sources (already checked): {computed}"
    user += f"\n\nQuestion: {question}\nAnswer using only the sources above, citing them as [n]."
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


# ---------------------------------------------------------------------------
# Local model (transformers)
# ---------------------------------------------------------------------------
def _resolve_model_path(name: str) -> str:
    """Return a local folder for the model when AGRI_MODEL_SOURCE=modelscope, otherwise the name unchanged.

    Hosts inside mainland China (e.g. ModelScope Studios) often cannot reach huggingface.co, so the weights
    are fetched from ModelScope (AGRI_MODELSCOPE_ID, default the same id) into AGRI_MODEL_CACHE.
    """
    if os.path.isdir(name) or os.environ.get("AGRI_MODEL_SOURCE", "hf").strip().lower() != "modelscope":
        return name
    model_id = os.environ.get("AGRI_MODELSCOPE_ID") or name
    try:
        from modelscope import snapshot_download

        print(f"[llm] downloading {model_id} from ModelScope (first start only)", flush=True)
        return snapshot_download(model_id, cache_dir=os.environ.get("AGRI_MODEL_CACHE") or None)
    except Exception as error:  # noqa: BLE001
        print(f"[llm] ModelScope download of {model_id} failed ({type(error).__name__}: {error}); "
              f"trying Hugging Face", flush=True)
        return name


ADAPTER_WEIGHTS = "adapter_model.safetensors"
# Where to fetch the adapter weights when the host only received a Git LFS pointer (empty disables this).
ADAPTER_URL = os.environ.get("AGRI_ADAPTER_URL", "https://raw.githubusercontent.com/MSRishab007/"
                             "Intelligent-Agriculture-Information-System-Punjab/main/models/"
                             "pau_agri_smollm3_3b_qlora/adapter_model.safetensors")


def _usable_adapter(adapter: Optional[str]) -> Optional[str]:
    """The adapter folder to load, or None. If its weights are only a Git LFS pointer, they are downloaded into a
    copy of the folder in the temp directory; if that fails, the model runs without the adapter."""
    weights = os.path.join(adapter or "", ADAPTER_WEIGHTS)
    if not adapter or not os.path.isfile(weights) or os.path.getsize(weights) >= 10_000:
        return adapter
    print(f"[llm] {weights} is only {os.path.getsize(weights)} bytes (a Git LFS pointer)", flush=True)
    if ADAPTER_URL:
        import shutil
        import tempfile
        import urllib.request

        copy = os.path.join(tempfile.gettempdir(), "agriagent", "adapter")
        target = os.path.join(copy, ADAPTER_WEIGHTS)
        try:
            if not (os.path.isfile(target) and os.path.getsize(target) >= 10_000):
                shutil.copytree(adapter, copy, dirs_exist_ok=True)
                print(f"[llm] downloading the adapter weights from {ADAPTER_URL}", flush=True)
                request = urllib.request.Request(ADAPTER_URL, headers={"User-Agent": "AgriAgent-Punjab/1.0"})
                with urllib.request.urlopen(request, timeout=300) as response, open(target + ".part", "wb") as out:
                    shutil.copyfileobj(response, out)
                os.replace(target + ".part", target)
            if os.path.getsize(target) >= 10_000:
                return copy
        except Exception as error:  # noqa: BLE001
            print(f"[llm] adapter download failed ({type(error).__name__}: {error})", flush=True)
    print("[llm] WARNING: running without the adapter", flush=True)
    return None


def _load_local() -> None:
    global _model, _tokenizer, _load_error, _device
    if _model is not None:
        return
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    cuda = torch.cuda.is_available()
    dtype = (torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16) if cuda else torch.float32
    forced = os.environ.get("AGRI_LLM_DTYPE", "").strip().lower()  # e.g. bfloat16 halves CPU memory (3B: ~6 GB instead of ~12 GB)
    if forced in ("bfloat16", "float16", "float32"):
        dtype = getattr(torch, forced)
    threads = os.environ.get("AGRI_LLM_THREADS")  # containers often report the host's cores, not their CPU quota
    if threads and threads.isdigit() and not cuda:
        torch.set_num_threads(int(threads))
    try:
        name = _resolve_model_path(model_name())
        print(f"[llm] loading {name} ({dtype}, {'cuda' if cuda else 'cpu'})", flush=True)
        _tokenizer = AutoTokenizer.from_pretrained(name)
        kwargs: Dict[str, Any] = {"dtype": dtype}
        if cuda:
            kwargs["device_map"] = "auto"
        model = AutoModelForCausalLM.from_pretrained(name, **kwargs)
        # The project adapter was trained for JSON extraction, so it is off by default.
        adapter = _usable_adapter(os.environ.get("AGRI_LLM_ADAPTER"))
        if adapter and os.path.isdir(adapter):
            from peft import PeftModel

            model = PeftModel.from_pretrained(model, adapter)
            if os.environ.get("AGRI_LLM_MERGE_ADAPTER", "1") == "1":
                model = model.merge_and_unload()  # fold the LoRA weights in: same output, faster on CPU
            print(f"[llm] adapter loaded from {adapter}", flush=True)
        model.eval()
        print("[llm] model ready", flush=True)
        _device = "cuda" if cuda else "cpu"
        _model = model
        _load_error = None
    except Exception as error:  # noqa: BLE001
        _load_error = f"{type(error).__name__}: {error}"
        raise


def _stream_local(messages: List[Dict[str, str]], stop: threading.Event) -> Iterator[str]:
    import torch
    from transformers import StoppingCriteria, StoppingCriteriaList, TextIteratorStreamer

    with _lock:
        _load_local()
        try:
            prompt = _tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                                    enable_thinking=False)
        except TypeError:  # tokenizers without the enable_thinking switch
            prompt = _tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = _tokenizer(prompt, return_tensors="pt").to(_model.device)
        streamer = TextIteratorStreamer(_tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=600)

        class _Stop(StoppingCriteria):
            def __call__(self, *_args, **_kwargs) -> bool:  # browser closed or Stop pressed
                return stop.is_set()

        kwargs = dict(**inputs, streamer=streamer, max_new_tokens=MAX_NEW_TOKENS, do_sample=False,
                      repetition_penalty=1.05, stopping_criteria=StoppingCriteriaList([_Stop()]),
                      pad_token_id=_tokenizer.eos_token_id)
        worker = threading.Thread(target=lambda: _generate(kwargs), daemon=True)
        worker.start()
        for piece in streamer:
            if piece:
                yield piece
        worker.join()


def _generate(kwargs: Dict[str, Any]) -> None:
    import torch

    with torch.inference_mode():
        _model.generate(**kwargs)


# ---------------------------------------------------------------------------
# OpenAI-compatible server (Ollama, LM Studio, vLLM, llama.cpp server, hosted APIs)
# ---------------------------------------------------------------------------
def _stream_openai(messages: List[Dict[str, str]], stop: threading.Event) -> Iterator[str]:
    url = os.environ.get("AGRI_LLM_URL", "http://localhost:11434/v1").rstrip("/") + "/chat/completions"
    body = json.dumps({"model": model_name(), "messages": messages, "stream": True, "temperature": 0.1,
                       "max_tokens": MAX_NEW_TOKENS}).encode("utf-8")
    # Some hosted APIs sit behind Cloudflare, which rejects Python's default user agent.
    headers = {"Content-Type": "application/json", "User-Agent": "AgriAgent-Punjab/1.0"}
    if os.environ.get("AGRI_LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['AGRI_LLM_API_KEY']}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=300) as response:
        for raw in response:
            if stop.is_set():
                break
            line = raw.decode("utf-8", errors="ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
            except (ValueError, KeyError, IndexError):
                continue
            if delta:
                yield delta


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def stream(question: str, context: List[Dict[str, Any]], computed: str = "",
           stop: Optional[threading.Event] = None) -> Iterator[str]:
    """Yield the generated answer piece by piece. Raises if the backend fails."""
    stop = stop or threading.Event()
    messages = build_messages(question, context, computed)
    kind = backend()
    if kind == "local":
        yield from _stream_local(messages, stop)
    elif kind == "openai":
        yield from _stream_openai(messages, stop)


def device() -> Dict[str, Any]:
    """Where generation runs, so the page can set expectations: a CPU-only host writes slowly."""
    if backend() != "local":
        return {"device": "remote", "threads": None}
    threads = os.environ.get("AGRI_LLM_THREADS")
    return {"device": _device, "threads": int(threads) if threads and threads.isdigit() else (os.cpu_count() or None)}


def is_loaded() -> bool:
    return backend() != "local" or _model is not None


_warming = threading.Event()  # set while the background warm-up is downloading/loading the local model


def is_loading() -> bool:
    """True while the start-up warm-up is still downloading or loading the local model."""
    return backend() == "local" and _model is None and _warming.is_set()


def warm_up() -> None:
    """Load the local model in the background so the first question does not wait for it."""
    if backend() == "local" and _model is None:
        def load() -> None:
            try:
                with _lock:
                    _load_local()
            except Exception:  # noqa: BLE001 - reported through status()
                pass
            finally:
                _warming.clear()
        _warming.set()
        threading.Thread(target=load, daemon=True).start()


if __name__ == "__main__":  # quick check: python -m server.llm
    print(status())
    t0 = time.perf_counter()
    for piece in stream("What is the seed rate of wheat?", [{"n": 1, "source": "test", "locator": "x",
                                                            "text": "Use 40 kg seed per acre for wheat."}]):
        print(piece, end="", flush=True)
    print(f"\n{time.perf_counter() - t0:.1f}s")
