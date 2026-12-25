"""Turn the AI-generated training complaints into prompt and answer pairs (runs in the app's own environment).

    python -m tools.make_training_text && python -m tools.prepare_training      # writes training/generated/train_prompts.jsonl

The training environment then needs none of the app's packages. Development rows are refused.
"""
from __future__ import annotations

import hashlib
import json

from bench.suggestions import analysis_of, owned
from tools.make_training_text import OUT
from vestige import llm
from vestige.extract import Extractor


def examples(rows: list[dict]) -> list[dict]:
    """Exactly the prompts the app and the scorer use, with the labels as the answer."""
    ex, out = Extractor(), []
    for r in rows:
        if r["split"] != "train" or r["source"] != "AI-generated":
            raise SystemExit("only AI-generated training rows may be used here")
        a = analysis_of(r)
        answer = {"fraud_type": r["fraud_type"], **({"website_type": r["page"]["website_type"]} if a else {})}
        out.append({"task": "types", "prompt": llm.types_request(r["text"], a and a["title"], a and a["text"])[0], "answer": json.dumps(answer)})
        if items := owned(r, ex):
            out.append({"task": "owners", "prompt": llm.owners_request(r["text"], [i["shown"] for i in items])[0],
                        "answer": json.dumps({"owners": [i["truth"] for i in items]})})
    return out


def main() -> None:
    rows = [json.loads(x) for x in (OUT / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    pairs = examples(rows)
    body = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in pairs).encode("utf-8")
    (OUT / "train_prompts.jsonl").write_bytes(body)
    print(f"{len(pairs)} training examples from {len(rows)} AI-generated complaints, sha256 {hashlib.sha256(body).hexdigest()[:16]}")


if __name__ == "__main__":
    main()
