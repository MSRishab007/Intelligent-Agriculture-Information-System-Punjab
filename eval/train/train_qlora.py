"""
eval/train/train_qlora.py
QLoRA Fine-Tuning & Held-Out Inference Script for HuggingFaceTB/SmolLM3-3B
Includes:
  1. SmolLM3-3B hybrid reasoning control (`/no_think` + `enable_thinking=False`) for strict JSON output.
  2. VRAM-safe training config (`batch_size=1`, `grad_accum=8`, `gradient_checkpointing=True`).
  3. Version-proof `SFTConfig` / `SFTTrainer` initialization (no `warmup_ratio` TypeError).
"""
import os
import sys
import re
import inspect
import json
import torch
from datasets import load_dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    TrainingArguments,
)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training, PeftModel
import trl
from trl import SFTTrainer

# Ensure project root is in sys.path and set as working directory
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
os.chdir(PROJECT_ROOT)

# Switched Base Model to SmolLM3-3B (Instruction-Tuned)
MODEL_ID = "HuggingFaceTB/SmolLM3-3B"
TRAIN_FILE = (
    "eval/cases/train/qlora_train_200.jsonl"
    if os.path.exists("eval/cases/train/qlora_train_200.jsonl")
    else (
        "eval/train/qlora_train_200.jsonl"
        if os.path.exists("eval/train/qlora_train_200.jsonl")
        else "eval/train/qlora_train_50.jsonl"
    )
)
CASES_DIR = "eval/cases"
OUTPUT_ADAPTER_DIR = "models/pau_agri_smollm3_3b_qlora"
PREDICTIONS_DIR = "eval/predictions"

# `/no_think` instructs SmolLM3's chat_template.jinja to disable extended thinking mode
SYSTEM_INSTRUCTION = (
    "/no_think\n"
    "You are a precision agricultural extraction model for Punjab (India). "
    "Output ONLY a valid JSON list of objects (no markdown prose, no thinking blocks) with exact keys: "
    "crop, variety_or_context, location_lgd (3=Punjab, 27=Amritsar, 28=Bathinda, 29=Faridkot, "
    "30=Fatehgarh Sahib, 31=Firozpur, 32=Gurdaspur, 33=Hoshiarpur, 34=Jalandhar, 35=Kapurthala, "
    "37=Ludhiana, 604=Barnala, 650=Fazilka), location_name, period, "
    "variable (VARIETY_POTENTIAL_YIELD for variety prose yields; UREA_LOW_N_SOIL, UREA_MEDIUM_N_SOIL, "
    "UREA_HIGH_N_SOIL, SSP_MEDIUM_P_SOIL, DAP_MEDIUM_P_SOIL for fertilizer tables; MSP_PRICE for MSP tables; "
    "AREA, PRODUCTION, YIELD for District APY tables), raw_value, raw_unit, "
    "value (1 quintal/acre = 247.105 kg/ha; 1 000 ha = 1000 ha; 1 000 tonnes = 1000 tonnes), and unit "
    "(kg/ha, kg/acre, INR/100kg, ha, tonnes)."
)


def apply_smollm3_chat_template(tokenizer, messages, add_generation_prompt: bool = False) -> str:
    """Applies SmolLM3 chat template with `enable_thinking=False` for direct JSON output."""
    try:
        return tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=add_generation_prompt,
            enable_thinking=False,
        )
    except TypeError:
        return tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=add_generation_prompt,
        )


def strip_thinking_blocks(raw_output: str) -> str:
    """Removes any `<think>...</think>` blocks if emitted during generation."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_output, flags=re.DOTALL)
    cleaned = cleaned.replace("<think>", "").replace("</think>", "").strip()
    return cleaned


def train_qlora_adapter() -> None:
    os.makedirs(OUTPUT_ADAPTER_DIR, exist_ok=True)
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    has_cuda = torch.cuda.is_available()
    use_bf16 = has_cuda and torch.cuda.is_bf16_supported()
    use_fp16 = has_cuda and not use_bf16
    compute_dtype = torch.bfloat16 if use_bf16 else (torch.float16 if use_fp16 else torch.float32)

    print(f"[INFO] Model={MODEL_ID} | CUDA={has_cuda} | bf16={use_bf16} | fp16={use_fp16} | dtype={compute_dtype}")

    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    if has_cuda:
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=compute_dtype,
            bnb_4bit_use_double_quant=True,
        )
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            quantization_config=bnb_config,
            torch_dtype=compute_dtype,
            device_map="auto",
            trust_remote_code=True,
        )
        model.config.use_cache = False
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            torch_dtype=torch.float32,
            trust_remote_code=True,
        )

    peft_config = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(model, peft_config)

    # Ensure trainable LoRA weights match compute_dtype
    for param in model.parameters():
        if param.requires_grad:
            param.data = param.data.to(compute_dtype)

    model.print_trainable_parameters()

    dataset = load_dataset("json", data_files=TRAIN_FILE, split="train")

    def format_chat(example):
        msgs = list(example["messages"])
        if msgs and msgs[0]["role"] == "system":
            msgs[0]["content"] = SYSTEM_INSTRUCTION
        return {"text": apply_smollm3_chat_template(tokenizer, msgs, add_generation_prompt=False)}

    dataset = dataset.map(format_chat, remove_columns=dataset.column_names)

    sft_init_params = inspect.signature(SFTTrainer.__init__).parameters
    use_sft_config = hasattr(trl, "SFTConfig") and "dataset_text_field" not in sft_init_params

    if use_sft_config:
        from trl import SFTConfig
        sft_cfg_params = inspect.signature(SFTConfig.__init__).parameters
        cfg_kwargs = dict(
            output_dir=OUTPUT_ADAPTER_DIR,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            gradient_checkpointing=True,
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            num_train_epochs=3,
            logging_steps=5,
            bf16=use_bf16,
            fp16=use_fp16,
            optim="paged_adamw_8bit" if has_cuda else "adamw_torch",
            save_strategy="epoch",
            report_to="none",
            dataset_text_field="text",
        )
        if "max_seq_length" in sft_cfg_params:
            cfg_kwargs["max_seq_length"] = 1536
        elif "max_length" in sft_cfg_params:
            cfg_kwargs["max_length"] = 1536

        training_args = SFTConfig(**cfg_kwargs)
        trainer_kwargs = dict(model=model, train_dataset=dataset, args=training_args)
        if "processing_class" in sft_init_params:
            trainer_kwargs["processing_class"] = tokenizer
        elif "tokenizer" in sft_init_params:
            trainer_kwargs["tokenizer"] = tokenizer

        trainer = SFTTrainer(**trainer_kwargs)
    else:
        training_args = TrainingArguments(
            output_dir=OUTPUT_ADAPTER_DIR,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            gradient_checkpointing=True,
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            num_train_epochs=3,
            logging_steps=5,
            bf16=use_bf16,
            fp16=use_fp16,
            optim="paged_adamw_8bit" if has_cuda else "adamw_torch",
            save_strategy="epoch",
            report_to="none",
        )
        trainer = SFTTrainer(
            model=model,
            train_dataset=dataset,
            dataset_text_field="text",
            max_seq_length=1536,
            tokenizer=tokenizer,
            args=training_args,
        )

    trainer.train()
    model.save_pretrained(OUTPUT_ADAPTER_DIR)
    tokenizer.save_pretrained(OUTPUT_ADAPTER_DIR)
    print(f"[SUCCESS] Saved SmolLM3-3B QLoRA adapter weights to {OUTPUT_ADAPTER_DIR}")

    # Free training memory before running inference
    del trainer
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def run_held_out_inference() -> None:
    """Runs both Base SmolLM3-3B and QLoRA Adapter on the 20 held-out cases in `eval/cases/`."""
    os.makedirs(PREDICTIONS_DIR, exist_ok=True)
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    has_cuda = torch.cuda.is_available()
    use_bf16 = has_cuda and torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if use_bf16 else (torch.float16 if has_cuda else torch.float32)

    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    if has_cuda:
        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=dtype,
            bnb_4bit_use_double_quant=True,
        )
        base_model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            quantization_config=bnb_config,
            torch_dtype=dtype,
            device_map="auto",
            trust_remote_code=True,
        )
    else:
        base_model = AutoModelForCausalLM.from_pretrained(
            MODEL_ID,
            torch_dtype=dtype,
            trust_remote_code=True,
        )

    adapter_model = PeftModel.from_pretrained(base_model, OUTPUT_ADAPTER_DIR)
    adapter_model.eval()

    for fname in sorted(os.listdir(CASES_DIR)):
        if not fname.endswith(".txt"):
            continue
        case_id = fname.replace(".txt", "")
        with open(os.path.join(CASES_DIR, fname), "r", encoding="utf-8") as f:
            user_text = f.read().strip()

        messages = [
            {"role": "system", "content": SYSTEM_INSTRUCTION},
            {"role": "user", "content": user_text[:3000]},
        ]
        prompt = apply_smollm3_chat_template(tokenizer, messages, add_generation_prompt=True)
        inputs = tokenizer(prompt, return_tensors="pt").to(adapter_model.device)

        # 1. Base Model (adapter disabled)
        with torch.no_grad(), adapter_model.disable_adapter():
            out_base = adapter_model.generate(**inputs, max_new_tokens=1024, do_sample=False)
        base_resp = tokenizer.decode(out_base[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
        base_resp = strip_thinking_blocks(base_resp)

        # 2. QLoRA Adapter enabled
        with torch.no_grad():
            out_adap = adapter_model.generate(**inputs, max_new_tokens=1024, do_sample=False)
        adap_resp = tokenizer.decode(out_adap[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)
        adap_resp = strip_thinking_blocks(adap_resp)

        with open(os.path.join(PREDICTIONS_DIR, f"{case_id}_preds.json"), "w", encoding="utf-8") as pf:
            json.dump({"case_id": case_id, "base_raw": base_resp, "adapter_raw": adap_resp}, pf, indent=2)
        print(f"  [Saved Predictions] {case_id}_preds.json")


if __name__ == "__main__":
    train_qlora_adapter()
    run_held_out_inference()