"""Optional local LLM (Ollama) adapter.

The LLM has two narrow jobs:
  1. propose indicators from complaint text (every proposal is grounded against the source: values not
     literally present are rejected and logged);
  2. RECOMMEND a website type and fraud type, chosen from the configured category ids.
It never scores risk and never decides anything. If Ollama is not running, the deterministic
pipeline carries every result and the record says so.
"""
from __future__ import annotations

import json
import urllib.request

from . import config

EXTRACT_PROMPT = """You extract cyber-fraud indicators from an Indian police complaint (English or Tanglish).
Return ONLY JSON: {{"items": [{{"type": "...", "value": "...", "role": "suspect|complainant|unknown"}}]}}
Allowed types: url, domain, phone, whatsapp, email, upi, bank_account, telegram, instagram, facebook, crypto_wallet, payment_link.
Copy each value EXACTLY as written in the text. Do not invent values. role=complainant for the victim's own details.
Complaint:
\"\"\"{text}\"\"\""""

CLASSIFY_PROMPT = """You assist a cyber patrolling officer. Recommend ONE website type and ONE fraud type.
Website type ids: {wt}
Fraud type ids: {ft}
Return ONLY JSON: {{"website_type": "<id>", "fraud_type": "<id>", "confidence": 0.0-1.0, "reason": "<one sentence>"}}
Complaint narrative: \"\"\"{narrative}\"\"\"
Page title: {title}
Page text (excerpt): \"\"\"{page}\"\"\""""


# The reply is held to this shape while it is generated. With plain JSON mode small models often echo the complaint instead.
EXTRACT_TYPES = ["url", "domain", "phone", "whatsapp", "email", "upi", "bank_account", "telegram", "instagram", "facebook",
                 "crypto_wallet", "payment_link"]
EXTRACT_SCHEMA = {"type": "object", "required": ["items"], "properties": {"items": {"type": "array", "maxItems": 25, "items": {
    "type": "object", "required": ["type", "value", "role"], "properties": {
        "type": {"type": "string", "enum": EXTRACT_TYPES}, "value": {"type": "string", "maxLength": 300},
        "role": {"type": "string", "enum": ["suspect", "complainant", "unknown"]}}}}}}


def enabled() -> bool:
    return bool(config.settings().get("llm", {}).get("enabled"))


def _call(prompt: str, model: str | None = None, schema: dict | None = None) -> dict | None:
    s = config.settings()["llm"]
    body = json.dumps({"model": model or s["model"], "prompt": prompt, "stream": False, "format": schema or "json",
                       # hybrid "thinking" models otherwise spend minutes reasoning before a short JSON answer
                       "think": False, "options": {"temperature": 0, "num_predict": 1500}}).encode()
    req = urllib.request.Request(s["base_url"].rstrip("/") + "/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=s.get("timeout_seconds", 60)) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return json.loads(payload.get("response", "{}"))
    except Exception:  # noqa: BLE001 - offline LLM must never break the pipeline
        return None


def status() -> dict:
    s = config.settings()["llm"]
    if not s.get("enabled"):
        return {"enabled": False, "reachable": False, "model": s.get("model")}
    try:
        with urllib.request.urlopen(s["base_url"].rstrip("/") + "/api/tags", timeout=3) as r:
            tags = json.loads(r.read().decode())
        models = [m.get("name") for m in tags.get("models", [])]
        return {"enabled": True, "reachable": True, "model": s["model"], "model_present": s["model"] in models}
    except Exception:  # noqa: BLE001
        return {"enabled": True, "reachable": False, "model": s["model"]}


def installed(model: str) -> bool:
    """Is this model already in the local Ollama? Nothing is downloaded."""
    try:
        with urllib.request.urlopen(config.settings()["llm"]["base_url"].rstrip("/") + "/api/tags", timeout=5) as r:
            return model in {m.get("name") for m in json.loads(r.read().decode()).get("models", [])}
    except (OSError, ValueError):
        return False


def propose_indicators(text: str) -> list[dict] | None:
    if not enabled() or not text:
        return None
    return propose_with(config.settings()["llm"]["model"], text)


def propose_with(model: str, text: str) -> list[dict] | None:
    """Ask one named local model for indicators (also used by bench/extraction.py). None = no usable answer."""
    out = _call(EXTRACT_PROMPT.format(text=text[:6000]), model, EXTRACT_SCHEMA)
    if not out or not isinstance(out.get("items"), list):
        return None
    return [i for i in out["items"] if isinstance(i, dict)]


def recommend(narrative: str, title: str, page_text: str) -> dict | None:
    if not enabled():
        return None
    cats = config.load("categories")
    wt = [c["id"] for c in cats["website_types"]]
    ft = [c["id"] for c in cats["fraud_types"]]
    out = _call(CLASSIFY_PROMPT.format(wt=", ".join(wt), ft=", ".join(ft), narrative=(narrative or "")[:2500],
                                       title=title or "", page=(page_text or "")[:2500]))
    if not out:
        return None
    if out.get("website_type") not in wt or out.get("fraud_type") not in ft:
        return {"rejected": True, "raw": out, "reason": "LLM returned a category outside the configured list"}
    try:
        out["confidence"] = max(0.0, min(1.0, float(out.get("confidence", 0.5))))
    except (TypeError, ValueError):
        out["confidence"] = 0.5
    return out
