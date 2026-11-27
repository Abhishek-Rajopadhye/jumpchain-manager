"""Rank fusion for combining retrievers."""
from __future__ import annotations

from typing import Hashable, Sequence, TypeVar

K = TypeVar("K", bound=Hashable)


def reciprocal_rank_fusion(rankings: Sequence[Sequence[K]], k: int = 60) -> dict[K, float]:
    """
    Reciprocal Rank Fusion: an item's score is the sum over rankings of 1 / (k + rank). It needs no score
    calibration between retrievers (BM25 scores and vector distances are not comparable), which is why it is the
    standard way to merge a keyword and a vector ranking.
    """
    fused: dict[K, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            fused[item] = fused.get(item, 0.0) + 1.0 / (k + rank)
    return fused
