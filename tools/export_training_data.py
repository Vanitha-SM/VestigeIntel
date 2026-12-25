"""Export officer-verified labels as a training set for whoever trains/fine-tunes models.

    python tools/export_training_data.py            -> data/training/*.jsonl

Files:
  website_labels.jsonl    one row per officer-reviewed website: page title/text, complaint narratives,
                          AI recommendation, the officer's FINAL website/fraud type, decision, remarks.
  indicator_labels.jsonl  extraction corrections: indicator value, type, role, context, verified flag
                          (officer-rejected extractions have verified=0 -> negative examples).
  link_labels.jsonl       officer link decisions (remove/confirm) and identifier decisions (genuine/shared/decoy)
                          with the evidence the linker used -> supervision for the linking weights.
Only decisions made by people are exported; nothing here is a model output presented as ground truth.
Complainant personal details are never exported.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vestige import config, db  # noqa: E402


def main() -> None:
    out = config.data_dir() / "training"
    out.mkdir(parents=True, exist_ok=True)
    n = {"website": 0, "indicator": 0, "link": 0}
    with open(out / "website_labels.jsonl", "w", encoding="utf-8") as f:
        for rv in db.rows("SELECT * FROM reviews WHERE target_type='website' ORDER BY id"):
            w = db.one("SELECT * FROM websites WHERE id=?", (int(rv["target_id"]),))
            if not w:
                continue
            cap = db.one("SELECT title, text_excerpt, final_url FROM captures WHERE website_id=? AND profile='desktop' ORDER BY id DESC LIMIT 1", (w["id"],)) or {}
            comps = [r["narrative"] for r in db.rows("SELECT c.narrative FROM complaints c JOIN website_complaints wc ON wc.complaint_id=c.complaint_id WHERE wc.website_id=?", (w["id"],))]
            val = db.unj(rv["value"], {}) or {}
            f.write(json.dumps({"url": w["url"], "final_url": cap.get("final_url"), "page_title": cap.get("title"), "page_text": cap.get("text_excerpt"),
                                "complaint_narratives": comps, "ai_recommendation": val.get("ai_recommendation"), "decision": rv["decision"],
                                "label_website_type": val.get("website_type"), "label_fraud_type": val.get("fraud_type"),
                                "remarks": rv["remarks"], "reviewer": rv["username"], "ts": rv["ts"]}, ensure_ascii=False) + "\n")
            n["website"] += 1
    with open(out / "indicator_labels.jsonl", "w", encoding="utf-8") as f:
        reviewed = {r["target"] for r in db.rows("SELECT target FROM audit WHERE action='review_indicator'")}
        for i in db.rows("SELECT * FROM indicators WHERE role!='complainant'"):
            key = f"{i['complaint_id']}:{i['type']}:{i['normalized']}"
            f.write(json.dumps({"complaint_id": i["complaint_id"], "type": i["type"], "value": i["value"], "normalized": i["normalized"],
                                "role": i["role"], "context": i["context"], "method": i["method"], "verified": i["verified"],
                                "officer_reviewed": key in reviewed}, ensure_ascii=False) + "\n")
            n["indicator"] += 1
    link = db.kv_get("linking", {}) or {}
    by_pair = {f"{l['a']}|{l['b']}": l for l in link.get("links", [])}
    with open(out / "link_labels.jsonl", "w", encoding="utf-8") as f:
        for o in db.rows("SELECT * FROM link_overrides"):
            l = by_pair.get(o["pair"], {})
            f.write(json.dumps({"kind": "link", "pair": o["pair"], "label": o["action"], "evidence": l.get("evidence"),
                                "narrative_similarity": l.get("narrative_similarity"), "remarks": o["remarks"], "reviewer": o["username"]}, ensure_ascii=False) + "\n")
            n["link"] += 1
        for o in db.rows("SELECT * FROM identifier_overrides"):
            f.write(json.dumps({"kind": "identifier", "identifier": o["key"], "label": o["action"], "remarks": o["remarks"], "reviewer": o["username"]}, ensure_ascii=False) + "\n")
            n["link"] += 1
    print(f"wrote {out}: {n}")


if __name__ == "__main__":
    main()
