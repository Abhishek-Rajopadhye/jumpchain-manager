"""
BM25 keyword ranking over one document's options.

Replaces the earlier "how many query words appear" score: BM25 weights rare words higher, discounts long
descriptions and (here) counts a title hit three times as much as a description hit, which is what people expect
when they type an option's name.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from app.parsers.schema import ParsedDocument

_TOKEN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an the of to and or in on at by for with from is are be it its this that these those what which who how do does did i me my "
    "we you your can could would should will want need give show tell about best good any some there their them than then so as if "
    "have has had get take taking pick please suggest build".split()
)
TITLE_WEIGHT = 3


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


class Bm25Index:
    """BM25 over the options of a single document. Build once, query many times."""

    def __init__(self, doc: ParsedDocument, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self._ids: list[str] = []
        self._tf: list[Counter] = []
        self._len: list[int] = []
        df: Counter = Counter()
        for sec in doc.sections:
            for opt in sec.options:
                tokens = tokenize(opt.title) * TITLE_WEIGHT + tokenize(sec.title) + tokenize(opt.description or "")
                tf = Counter(tokens)
                self._ids.append(opt.id)
                self._tf.append(tf)
                self._len.append(len(tokens))
                df.update(tf.keys())
        n = len(self._ids)
        self._avg = (sum(self._len) / n) if n else 0.0
        self._idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        """(option_id, score) best first, scores scaled so the best is 1.0; options sharing no word with the query are omitted."""
        terms = set(tokenize(query))
        scored: list[tuple[str, float]] = []
        for i, tf in enumerate(self._tf):
            s = 0.0
            for t in terms:
                f = tf.get(t)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * self._len[i] / (self._avg or 1))
                s += self._idf.get(t, 0.0) * f * (self.k1 + 1) / denom
            if s > 0:
                scored.append((self._ids[i], s))
        scored.sort(key=lambda x: (-x[1], x[0]))
        top = scored[:top_k]
        best = top[0][1] if top else 1.0
        return [(i, s / best) for i, s in top]
