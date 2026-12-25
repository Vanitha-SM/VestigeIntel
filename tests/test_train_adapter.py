"""Data handling of the training script. Needs PyTorch, so it is skipped in the app's own environment."""
import random

import pytest

torch = pytest.importorskip("torch")

from tools import train_adapter as ta  # noqa: E402


def test_answers_line_up_when_padded():
    c = ta.collate([([1, 2, 3, 4, 5], 2), ([6, 7, 8], 1)], pad=0)
    assert c["ids"].tolist() == [[1, 2, 3, 4, 5], [0, 0, 6, 7, 8]] and c["mask"][1].tolist() == [0, 0, 1, 1, 1]
    assert c["target"].tolist() == [[4, 5], [-100, 8]] and c["keep"] == 3


def test_every_example_is_used_once_and_order_is_repeatable():
    data = [([0] * n, 1) for n in range(1, 50)]
    a, b = (ta.batches(data, 4, random.Random("x")) for _ in range(2))
    assert a == b and sorted(i for g in a for i in g) == list(range(49))
