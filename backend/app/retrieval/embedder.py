"""Offline feature projection and OpenAI-compatible dense embeddings."""

from collections import Counter
from collections.abc import Sequence
from functools import cache
from zlib import crc32

import httpx
import numpy as np

from app.retrieval.tokenizer import tokenize


class ProviderError(RuntimeError):
    """A sanitized error from a remote model provider."""


def _normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms > 0)


@cache
def _projection() -> np.ndarray:
    # Sample orthonormal columns from a cosine basis. Seed both the column
    # selection and the input signs without requiring a dense QR decomposition.
    rng = np.random.default_rng(3568)
    width = 4096
    frequencies = rng.choice(np.arange(1, width), size=384, replace=False)
    basis = np.cos(np.pi / width * (np.arange(width)[:, None] + 0.5) * frequencies)
    basis *= rng.choice([-1, 1], size=(width, 1)) * np.sqrt(2 / width)
    return basis.astype(np.float32)


class LocalProjEmbedder:
    model_name = "local_proj_384"
    dimension = 384

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        projection = _projection()
        vectors = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for i, text in enumerate(texts):
            counts = Counter((f"word:{token.casefold()}", 2.0) for token in tokenize(text))
            for word in text.casefold().split():
                for n in (2, 3):
                    counts.update((f"{n}:{word[j : j + n]}", 1.0) for j in range(len(word) - n + 1))
            for (feature, weight), count in counts.items():
                h = crc32(feature.encode())
                vectors[i] += projection[h % len(projection)] * weight * np.log1p(count)
        return _normalize(vectors)

    def embed_query(self, query: str) -> np.ndarray:
        return self.embed_texts([query])[0]


class OpenAICompatEmbedder:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.siliconflow.cn/v1",
        model: str = "BAAI/bge-m3",
        dimension: int = 1024,
    ) -> None:
        self._key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.dimension = dimension

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        batches = []
        try:
            with httpx.Client(timeout=30) as client:
                for start in range(0, len(texts), 32):
                    batch = list(texts[start : start + 32])
                    response = client.post(
                        f"{self.base_url}/embeddings",
                        headers={"Authorization": f"Bearer {self._key}"},
                        json={"model": self.model_name, "input": batch},
                    )
                    response.raise_for_status()
                    rows = sorted(response.json()["data"], key=lambda row: row["index"])
                    if [row["index"] for row in rows] != list(range(len(batch))):
                        raise ValueError("Invalid embedding indices")
                    vectors = np.array([row["embedding"] for row in rows], dtype=np.float32)
                    if (
                        vectors.shape != (len(batch), self.dimension)
                        or not np.isfinite(vectors).all()
                    ):
                        raise ValueError("Invalid embedding vectors")
                    batches.append(_normalize(vectors))
        except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
            raise ProviderError("Embedding provider request failed.") from None
        return np.concatenate(batches)

    def embed_query(self, query: str) -> np.ndarray:
        return self.embed_texts([query])[0]
