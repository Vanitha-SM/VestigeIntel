"""Put a trained adapter into its base model and install the result in the local Ollama (runs in .venv-train).

    .venv-train/Scripts/python -m tools.build_model --name vestige-types --run training/runs/<folder>
    .venv-train/Scripts/python -m tools.build_model --name qwen3-4b-base          # the untrained base, packaged the same way

Nothing is downloaded. The word list comes from the Qwen3 model already installed in Ollama, after checking that it is the same one,
and the 4-bit step uses the llama-quantize program that comes with Ollama.
"""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO

import torch
from safetensors import safe_open

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "training" / "models" / "Qwen3-4B"
F32, F16, ALIGN = 0, 1, 32
SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
PARTS = {"self_attn.q_proj": "attn_q", "self_attn.k_proj": "attn_k", "self_attn.v_proj": "attn_v", "self_attn.o_proj": "attn_output",
         "self_attn.q_norm": "attn_q_norm", "self_attn.k_norm": "attn_k_norm", "mlp.gate_proj": "ffn_gate", "mlp.up_proj": "ffn_up",
         "mlp.down_proj": "ffn_down", "input_layernorm": "attn_norm", "post_attention_layernorm": "ffn_norm"}
# Exactly the text layout used in training: one user message, then the closed, empty thinking block.
MODELFILE = '''FROM {gguf}
TEMPLATE """{{{{- range .Messages }}}}<|im_start|>{{{{ .Role }}}}
{{{{ .Content }}}}<|im_end|>
{{{{ end }}}}<|im_start|>assistant
<think>

</think>

"""
PARAMETER stop <|im_end|>
PARAMETER stop <|im_start|>
PARAMETER temperature 0
'''


def _text(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def _read(f: BinaryIO, fmt: str):
    return struct.unpack("<" + fmt, f.read(struct.calcsize("<" + fmt)))[0]


def _value(f: BinaryIO, kind: int):
    if kind == 8:
        return f.read(_read(f, "Q")).decode("utf-8")
    if kind == 9:
        inner, n = _read(f, "I"), _read(f, "Q")
        return [_value(f, inner) for _ in range(n)]
    return _read(f, SCALARS[kind])


def tokenizer_entries(gguf: Path) -> tuple[dict[str, bytes], list[str]]:
    """The tokenizer entries of an installed model as raw bytes, and its word list for checking."""
    raw, words = {}, []
    with gguf.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise SystemExit(f"{gguf} is not a GGUF file")
        _read(f, "I"), _read(f, "Q")
        for _ in range(_read(f, "Q")):
            key, start = _value(f, 8), f.tell()
            value, end = _value(f, _read(f, "I")), f.tell()
            if key.startswith("tokenizer.ggml."):
                f.seek(start)
                raw[key] = f.read(end - start)
                f.seek(end)
            if key == "tokenizer.ggml.tokens":
                words = value
    return raw, words


def check_words(words: list[str]) -> None:
    t = json.loads((BASE / "tokenizer.json").read_text(encoding="utf-8"))
    own = {**t["model"]["vocab"], **{a["content"]: a["id"] for a in t["added_tokens"]}}
    wrong = [w for w, i in own.items() if i >= len(words) or words[i] != w]
    if wrong:
        raise SystemExit(f"the installed model's word list differs from the base model's in {len(wrong)} places")


def gguf_name(name: str) -> str:
    fixed = {"model.embed_tokens.weight": "token_embd.weight", "model.norm.weight": "output_norm.weight"}
    if name in fixed:
        return fixed[name]
    _, _, layer, rest = name.split(".", 3)
    return f"blk.{layer}.{PARTS[rest.removesuffix('.weight')]}.weight"


def merged(name: str, weight: torch.Tensor, adapter: dict[str, torch.Tensor], scale: float) -> torch.Tensor:
    """The base weight plus what training added to it."""
    key = "base_model.model." + name.removesuffix(".weight")
    a, b = adapter.pop(key + ".lora_A.weight", None), adapter.pop(key + ".lora_B.weight", None)
    return weight.float() if a is None else weight.float() + scale * (b.float() @ a.float())


def write_gguf(out: Path, tokenizer: dict[str, bytes], adapter: dict[str, torch.Tensor], scale: float) -> None:
    c = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    u32, f32, text = (lambda v: struct.pack("<II", 4, v)), (lambda v: struct.pack("<If", 6, v)), (lambda v: struct.pack("<I", 8) + _text(v))
    meta = {"general.architecture": text("qwen3"), "general.name": text(out.stem), "general.file_type": u32(1), "general.quantization_version": u32(2),
            "qwen3.block_count": u32(c["num_hidden_layers"]), "qwen3.context_length": u32(c["max_position_embeddings"]),
            "qwen3.embedding_length": u32(c["hidden_size"]), "qwen3.feed_forward_length": u32(c["intermediate_size"]),
            "qwen3.attention.head_count": u32(c["num_attention_heads"]), "qwen3.attention.head_count_kv": u32(c["num_key_value_heads"]),
            "qwen3.attention.key_length": u32(c["head_dim"]), "qwen3.attention.value_length": u32(c["head_dim"]),
            "qwen3.attention.layer_norm_rms_epsilon": f32(c["rms_norm_eps"]), "qwen3.rope.freq_base": f32(c["rope_theta"]), **tokenizer}
    files = [safe_open(p, "pt") for p in sorted(BASE.glob("*.safetensors"))]
    names = [(f, n) for f in files for n in f.keys() if not (n == "lm_head.weight" and c["tie_word_embeddings"])]
    head, offset = b"", 0
    for f, n in names:
        shape = f.get_slice(n).get_shape()
        kind = F16 if len(shape) == 2 else F32
        head += _text(gguf_name(n)) + struct.pack(f"<I{len(shape)}QIQ", len(shape), *reversed(shape), kind, offset)
        size = torch.Size(shape).numel() * (2 if kind == F16 else 4)
        offset += size + -size % ALIGN
    with out.open("wb") as o:
        o.write(b"GGUF" + struct.pack("<IQQ", 3, len(names), len(meta)) + b"".join(_text(k) + v for k, v in meta.items()) + head)
        o.write(b"\0" * (-o.tell() % ALIGN))
        for f, n in names:
            w = merged(n, f.get_tensor(n), adapter, scale)
            data = (w.half() if w.dim() == 2 else w).numpy().tobytes()
            o.write(data + b"\0" * (-len(data) % ALIGN))
    if adapter:
        raise SystemExit(f"{len(adapter)} trained weights have no place in the base model, for example {next(iter(adapter))}")


def installed_blob(model: str) -> Path:
    shown = subprocess.run(["ollama", "show", model, "--modelfile"], capture_output=True, encoding="utf-8", check=True).stdout
    return Path(next(line for line in shown.splitlines() if line.startswith("FROM "))[5:])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--run", type=Path, help="a finished training run; without it the untrained base is packaged")
    ap.add_argument("--words-from", default="qwen3:4b")
    args = ap.parse_args()
    torch.set_num_threads(4)
    adapter, scale = {}, 0.0
    if args.run:
        if not (args.run / "result.json").exists():
            raise SystemExit(f"{args.run} has not finished")
        lora = args.run / "checkpoint" / "adapter"
        cfg = json.loads((lora / "adapter_config.json").read_text(encoding="utf-8"))
        scale = cfg["lora_alpha"] / cfg["r"]
        with safe_open(lora / "adapter_model.safetensors", "pt") as f:
            adapter = {k: f.get_tensor(k) for k in f.keys()}
    tokenizer, words = tokenizer_entries(installed_blob(args.words_from))
    check_words(words)
    program = Path(shutil.which("ollama") or "").parent / "lib" / "ollama" / "llama-quantize.exe"
    if not program.exists():
        raise SystemExit(f"{program} is missing; this Ollama version cannot make the 4-bit file")
    with tempfile.TemporaryDirectory(dir=ROOT / "training" / "runs") as tmp:
        full, small = Path(tmp) / f"{args.name}.gguf", Path(tmp) / f"{args.name}-q4.gguf"
        write_gguf(full, tokenizer, adapter, scale)
        subprocess.run([str(program), str(full), str(small), "Q4_K_M", "4"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (Path(tmp) / "Modelfile").write_text(MODELFILE.format(gguf=small.as_posix()), encoding="utf-8")
        subprocess.run(["ollama", "create", args.name, "-f", str(Path(tmp) / "Modelfile")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"installed {args.name} in the local Ollama")


if __name__ == "__main__":
    main()
