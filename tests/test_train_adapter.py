"""Training and packaging scripts. Needs PyTorch, so it is skipped in the app's own environment."""
import random

import pytest

torch = pytest.importorskip("torch")

from tools import build_model as bm, train_adapter as ta  # noqa: E402


def test_answers_line_up_when_padded():
    c = ta.collate([([1, 2, 3, 4, 5], 2), ([6, 7, 8], 1)], pad=0)
    assert c["ids"].tolist() == [[1, 2, 3, 4, 5], [0, 0, 6, 7, 8]] and c["mask"][1].tolist() == [0, 0, 1, 1, 1]
    assert c["target"].tolist() == [[4, 5], [-100, 8]] and c["keep"] == 3


def test_every_example_is_used_once_and_order_is_repeatable():
    data = [([0] * n, 1) for n in range(1, 50)]
    a, b = (ta.batches(data, 4, random.Random("x")) for _ in range(2))
    assert a == b and sorted(i for g in a for i in g) == list(range(49))


def test_training_changes_are_added_to_the_right_weight_once():
    base, a, b = torch.zeros(3, 2), torch.tensor([[1.0, 2.0]]), torch.tensor([[1.0], [0.0], [2.0]])
    key = "base_model.model.model.layers.4.mlp.up_proj"
    adapter = {key + ".lora_A.weight": a, key + ".lora_B.weight": b}
    out = bm.merged("model.layers.4.mlp.up_proj.weight", base, adapter, 2.0)
    assert out.tolist() == [[2, 4], [0, 0], [4, 8]] and not adapter
    assert bm.merged("model.norm.weight", torch.ones(2), {}, 2.0).tolist() == [1, 1]
    assert bm.gguf_name("model.layers.4.mlp.up_proj.weight") == "blk.4.ffn_up.weight"


def test_packaging_refuses_a_wrong_file_and_an_unfinished_run(tmp_path, monkeypatch):
    (tmp_path / "x.gguf").write_bytes(b"not a model")
    with pytest.raises(SystemExit):
        bm.tokenizer_entries(tmp_path / "x.gguf")
    monkeypatch.setattr("sys.argv", ["x", "--name", "n", "--run", str(tmp_path)])
    with pytest.raises(SystemExit):
        bm.main()


def test_a_crash_while_saving_leaves_a_usable_checkpoint(tmp_path):
    assert ta.last_checkpoint(tmp_path) is None
    for name in ("checkpoint-new", "checkpoint-old"):                    # stopped between the two renames
        (tmp_path / name).mkdir()
        (tmp_path / name / "state.pt").write_bytes(b"x")
    assert ta.last_checkpoint(tmp_path).name == "checkpoint-old"
