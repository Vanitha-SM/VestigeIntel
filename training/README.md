# Training text for the type and whose-detail questions

**Everything here is AI-generated.** No line comes from a real complaint or from the human writers' workbooks.

| File | Used for | What it holds |
|---|---|---|
| `templates_train.yaml`, `plain_train.yaml` | training | 168 stories, 90 page texts and sentences that carry one detail |
| `templates_dev.yaml`, `plain_dev.yaml` | development scores only | 120 other stories, 54 other page texts, other sentences |

`plain_*` holds the ordinary wording most people use. `templates_*` holds unusual scenarios that avoid the obvious words.
Whole templates are kept apart, and `tests/test_suggestions.py` fails if a longer development template resembles a training one.
Short everyday phrases ("My phone number is ...") are naturally alike in both.

```
python -m tools.make_training_text                 # 3,000 training and 432 development complaints, same output every time
python -m bench.suggestions                        # score the rules
python -m bench.suggestions --model qwen3:4b       # and a model already installed in Ollama
```

The filled-in files (`training/generated/`) and model replies (`training/runs/`) stay out of git; they can be rebuilt.

## The training run
Run on 26 December 2026 on the project laptop (RTX 5070, 8 GB): Qwen3-4B, QLoRA, 5,729 questions from the 3,000 training complaints, two passes,
1,432 updates, 2 h 8 min, GPU use at most 6.19 GB, no interruption. Settings and seed are in `config.yaml`. Results: [MODEL_TEST_PLAN.md](../docs/MODEL_TEST_PLAN.md).

```
python -m tools.prepare_training                                       # app environment: write the questions and answers
python -m tools.train_adapter                                          # training environment; --trial for a short run, --resume <run> to continue
python -m tools.build_model --name vestige-types --run training/runs/<run>   # training environment: install it in Ollama
python -m bench.suggestions --model vestige-types:latest               # app environment: score it
```

## Limits
* One author wrote both sets, so development scores are kinder than real life. Only the human test rows can settle whether a model helps.
* The Tamil and Tanglish text has not been checked by a native speaker yet.
* "Fake website", "Other cyber-fraud website" and "category undetermined" have no templates, because they mean "none of the others".
