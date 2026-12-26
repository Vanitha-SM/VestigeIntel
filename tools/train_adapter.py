"""QLoRA fine-tuning on the AI-generated training text (runs in .venv-train, see training/requirements.txt).

    .venv-train/Scripts/python -m tools.train_adapter --trial      # a few updates: memory and time only, saves no model
    .venv-train/Scripts/python -m tools.train_adapter              # the full run
    .venv-train/Scripts/python -m tools.train_adapter --resume training/runs/<folder>

Reads training/generated/train_prompts.jsonl only (made by tools.prepare_training). Development rows are never opened here, and nothing is downloaded.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.metadata as versions
import json
import math
import os
import random
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ["USE_HUB_KERNELS"] = "NO"             # otherwise loading a model fetches extra GPU code from the internet

import torch  # noqa: E402
import yaml  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "training" / "generated" / "train_prompts.jsonl"


def encode(tok, pairs: list[dict], longest: int) -> tuple[list[tuple[list[int], int]], int]:
    """(tokens, answer length) per example, and how many were too long."""
    out, dropped = [], 0
    for p in pairs:
        head = tok.apply_chat_template([{"role": "user", "content": p["prompt"]}], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        h, a = tok(head, add_special_tokens=False)["input_ids"], tok(p["answer"] + "<|im_end|>", add_special_tokens=False)["input_ids"]
        if len(h) + len(a) > longest:
            dropped += 1
        else:
            out.append((h + a, len(a)))
    return out, dropped


def batches(data: list, size: int, r: random.Random) -> list[list[int]]:
    """Examples of similar length share a batch (less padding); the batches come in random order."""
    order = sorted(range(len(data)), key=lambda i: len(data[i][0]) + r.random() * 60)
    groups = [order[i:i + size] for i in range(0, len(order), size)]
    r.shuffle(groups)
    return groups


def collate(items: list, pad: int) -> dict:
    """Padding goes on the left, so all answers end together and only their part of the output is computed."""
    longest, answer = max(len(t) for t, _ in items), max(a for _, a in items)
    ids = torch.full((len(items), longest), pad)
    mask = torch.zeros((len(items), longest), dtype=torch.long)
    target = torch.full((len(items), answer), -100)
    for row, (t, a) in enumerate(items):
        ids[row, -len(t):], mask[row, -len(t):] = torch.tensor(t), 1
        target[row, -a:] = torch.tensor(t[-a:])
    return {"ids": ids, "mask": mask, "target": target, "keep": answer + 1}


def gpu_used_gb() -> float:
    q = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, check=True)
    return int(q.stdout.split()[0]) / 1024


def keep_awake() -> None:
    """Ask Windows not to sleep while this process runs. Changes no power setting: the request ends with the process."""
    if os.name == "nt" and not ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001):      # continuous, system required
        print("warning: Windows refused to stay awake; the run can still be resumed after sleep", flush=True)


def save(run: Path, model, opt, sched, update: int, log: list[dict]) -> None:
    """Write a whole new checkpoint before replacing the last one, so a crash at any moment leaves a usable one."""
    new, now, old = run / "checkpoint-new", run / "checkpoint", run / "checkpoint-old"
    shutil.rmtree(new, ignore_errors=True)
    model.save_pretrained(new / "adapter")
    torch.save({"opt": opt.state_dict(), "sched": sched.state_dict(), "update": update, "log": log,
                "rng": torch.get_rng_state(), "gpu_rng": torch.cuda.get_rng_state()}, new / "state.pt")
    if now.exists():
        shutil.rmtree(old, ignore_errors=True)
        now.rename(old)
    new.rename(now)
    shutil.rmtree(old, ignore_errors=True)


def last_checkpoint(run: Path) -> Path | None:
    return next((run / n for n in ("checkpoint", "checkpoint-old") if (run / n / "state.pt").exists()), None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trial", action="store_true")
    ap.add_argument("--resume", type=Path)
    args = ap.parse_args()
    if args.resume and not last_checkpoint(args.resume):
        raise SystemExit(f"{args.resume} has no checkpoint to continue from")
    keep_awake()
    from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    cfg = yaml.safe_load(((args.resume or ROOT / "training") / "config.yaml").read_text(encoding="utf-8"))
    random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    before = gpu_used_gb()
    tok = AutoTokenizer.from_pretrained(ROOT / cfg["base_model"])
    body = DATA.read_bytes()
    if args.resume and json.loads((args.resume / "about.json").read_text(encoding="utf-8"))["train_sha256"] != hashlib.sha256(body).hexdigest():
        raise SystemExit("the training text has changed since this run started; it cannot be continued")
    data, dropped = encode(tok, [json.loads(x) for x in body.decode("utf-8").splitlines()], cfg["max_tokens"])
    lengths = sorted(len(t) for t, _ in data)
    plan = [b for e in range(cfg["epochs"]) for b in batches(data, cfg["batch_size"], random.Random(f"{cfg['seed']}-{e}"))]
    total = len(plan) // cfg["accumulate"]
    print(f"{len(data)} examples ({dropped} too long, left out), {sum(lengths) / len(lengths):.0f} tokens on average, {lengths[-1]} at most; {total} updates in a full run", flush=True)

    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(ROOT / cfg["base_model"], quantization_config=quant, dtype=torch.bfloat16, device_map={"": 0})
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False})
    lora = cfg["lora"]
    if args.resume:
        model = PeftModel.from_pretrained(model, last_checkpoint(args.resume) / "adapter", is_trainable=True)
    else:
        model = get_peft_model(model, LoraConfig(r=lora["r"], lora_alpha=lora["alpha"], lora_dropout=lora["dropout"], target_modules=lora["targets"], task_type="CAUSAL_LM"))
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=cfg["learning_rate"], weight_decay=cfg["weight_decay"])
    warm = max(1, round(total * cfg["warmup_share"]))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / warm, 0.5 * (1 + math.cos(math.pi * min(1.0, s / total)))))
    start, log = 0, []
    if args.resume:
        state = torch.load(last_checkpoint(args.resume) / "state.pt", weights_only=True, map_location="cpu")
        opt.load_state_dict(state["opt"])
        sched.load_state_dict(state["sched"])
        start, log = state["update"], state["log"]
        torch.set_rng_state(state["rng"])
        torch.cuda.set_rng_state(state["gpu_rng"])
        print(f"continuing after update {start}", flush=True)
    print(f"model loaded: {torch.cuda.memory_allocated() / 2**30:.2f} GB, {sum(p.numel() for p in params) / 1e6:.1f} million trainable weights", flush=True)

    worst = 0
    if args.trial:                                   # the longest batches first, so the memory peak is the real one
        longest = sorted(plan, key=lambda b: -max(len(data[i][0]) for i in b))[:2 * cfg["accumulate"]]
        plan, total, worst = longest + plan, len(longest) // cfg["accumulate"] + cfg["trial_updates"], len(longest) // cfg["accumulate"]
    run = args.resume or ROOT / "training" / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + ("-trial" if args.trial else ""))
    run.mkdir(parents=True, exist_ok=True)
    if not args.resume:
        (run / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
        git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
        (run / "about.json").write_text(json.dumps({
            "training_text": "AI-generated", "train_sha256": hashlib.sha256(body).hexdigest(), "examples": len(data), "too_long": dropped, "commit": git, "gpu": torch.cuda.get_device_name(0),
            "packages": {p: versions.version(p) for p in ("torch", "transformers", "peft", "bitsandbytes", "accelerate")}}, indent=1), encoding="utf-8")

    model.train()
    tokens, peak_total, clock = 0, before, time.perf_counter()
    for update in range(start, total):
        if args.trial and update == worst + 2:       # the first ordinary updates still warm up the GPU
            torch.cuda.synchronize()
            clock, tokens = time.perf_counter(), 0
        loss_sum = 0.0
        for b in plan[update * cfg["accumulate"]:(update + 1) * cfg["accumulate"]]:
            c = collate([data[i] for i in b], tok.pad_token_id)
            logits = model(input_ids=c["ids"].cuda(), attention_mask=c["mask"].cuda(), logits_to_keep=c["keep"], use_cache=False).logits
            loss = torch.nn.functional.cross_entropy(logits[:, :-1].float().flatten(0, 1), c["target"].cuda().flatten(), ignore_index=-100)
            if not torch.isfinite(loss):
                raise SystemExit(f"the loss became {loss.item()} at update {update}; stopping")
            (loss / cfg["accumulate"]).backward()
            loss_sum += loss.item() / cfg["accumulate"]
            tokens += int(c["mask"].sum())
        torch.nn.utils.clip_grad_norm_(params, cfg["max_grad_norm"])
        opt.step()
        sched.step()
        opt.zero_grad(set_to_none=True)
        log.append({"update": update + 1, "loss": round(loss_sum, 4)})
        if (update + 1) % 10 == 0 or update < worst:
            peak_total = max(peak_total, gpu_used_gb())
            print(f"update {update + 1}/{total}  loss {loss_sum:.3f}  {tokens / (time.perf_counter() - clock):.0f} tokens/s  GPU {peak_total:.2f} GB in use", flush=True)
        if not args.trial and ((update + 1) % cfg["save_every"] == 0 or update + 1 == total):
            save(run, model, opt, sched, update + 1, log)
            (run / "log.jsonl").write_text("".join(json.dumps(x) + "\n" for x in log), encoding="utf-8")
            print(f"checkpoint saved after update {update + 1}", flush=True)
    torch.cuda.synchronize()
    spent = time.perf_counter() - clock
    report = {"peak_allocated_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2), "peak_reserved_gb": round(torch.cuda.max_memory_reserved() / 2**30, 2),
              "gpu_in_use_before_gb": round(before, 2), "gpu_in_use_peak_gb": round(peak_total, 2), "gpu_total_gb": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 2),
              "tokens_per_second": round(tokens / spent), "seconds": round(spent), "updates": total}
    if args.trial:
        report |= {"first_losses": [x["loss"] for x in log[worst:worst + 5]], "last_losses": [x["loss"] for x in log[-5:]],
                   "full_run_minutes": round(sum(lengths) * cfg["epochs"] / (tokens / spent) / 60)}
    (run / "result.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
