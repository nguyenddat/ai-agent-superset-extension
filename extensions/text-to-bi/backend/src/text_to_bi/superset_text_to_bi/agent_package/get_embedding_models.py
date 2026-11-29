from collections.abc import Sequence

import httpx

from text_to_bi.superset_text_to_bi.core.config import settings

from .embedding_contracts import EmbeddingModel, EmbeddingUnavailable
from .local_embeddings import LocalEmbedding, LocalEmbeddingOptions


class OpenAICompatibleEmbedding:
    def __init__(
        self, client: httpx.Client | None = None, model: str | None = None, dimensions: int | None = None,
        api_key: str | None = None, base_url: str | None = None,
    ) -> None:
        self.client = client or httpx.Client(timeout=60)
        self.model = model or settings.text2sql_embedding_model
        self.dimensions = dimensions or settings.text2sql_embedding_dimensions
        self.api_key = api_key
        self.base_url = base_url or settings.embedding_base_url

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            api_key = self.api_key if self.api_key is not None else settings.require_embedding_api_key()
        except RuntimeError as error:
            raise EmbeddingUnavailable("Chưa cấu hình API key cho dịch vụ embedding.") from error
        try:
            response = self.client.post(
                f"{self.base_url.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": self.model, "input": list(texts), "dimensions": self.dimensions},
            )
            response.raise_for_status()
            data = response.json()["data"]
            if len(data) != len(texts):
                raise ValueError("embedding count mismatch")
            vectors: list[list[float] | None] = [None] * len(texts)
            for item in data:
                index = item["index"]
                vector = item["embedding"]
                if not isinstance(index, int) or not 0 <= index < len(texts) or len(vector) != self.dimensions:
                    raise ValueError("invalid embedding response")
                vectors[index] = vector
            if any(vector is None for vector in vectors):
                raise ValueError("missing embedding")
            return [vector for vector in vectors if vector is not None]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
            raise EmbeddingUnavailable() from error

    def close(self) -> None:
        self.client.close()


def get_embedding_model() -> EmbeddingModel:
    if settings.CHAT_PROVIDER == "anthropic":
        return LocalEmbedding(LocalEmbeddingOptions(
            revision=settings.LOCAL_EMBEDDING_REVISION, cache_dir=settings.LOCAL_EMBEDDING_CACHE_DIR,
            batch_size=settings.LOCAL_EMBEDDING_BATCH_SIZE, max_length=settings.LOCAL_EMBEDDING_MAX_LENGTH,
            threads=settings.LOCAL_EMBEDDING_THREADS,
        ))
    return OpenAICompatibleEmbedding()
