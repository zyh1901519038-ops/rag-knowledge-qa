"""Okapi sparse scoring with positive, smoothed inverse document frequency."""

from collections import Counter
from collections.abc import Sequence
from math import log1p


def matched_terms(query_tokens: Sequence[str], document_tokens: set[str]) -> list[str]:
    return list(dict.fromkeys(term for term in query_tokens if term.casefold() in document_tokens))


class BM25Okapi:
    def __init__(
        self,
        corpus: Sequence[Sequence[str]],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.frequencies = [Counter(t.casefold() for t in row) for row in corpus]
        self.lengths = [len(row) for row in corpus]
        size = len(corpus)
        self.average = sum(self.lengths) / size if size else 0.0
        self.k1 = k1
        self.b = b
        df = Counter(term for row in self.frequencies for term in row)
        self.idf = {term: log1p((size - count + 0.5) / (count + 0.5)) for term, count in df.items()}

    def get_scores(self, query_tokens: Sequence[str]) -> list[float]:
        terms = set(t.casefold() for t in query_tokens) & self.idf.keys()
        if not terms:
            return [0.0] * len(self.lengths)
        scores = []
        for length, row in zip(self.lengths, self.frequencies, strict=True):
            norm = self.k1 * (1 - self.b + self.b * length / self.average)
            scores.append(
                sum(
                    self.idf[t] * row[t] * (self.k1 + 1) / (row[t] + norm)
                    for t in sorted(terms & row.keys())
                )
            )
        return scores
