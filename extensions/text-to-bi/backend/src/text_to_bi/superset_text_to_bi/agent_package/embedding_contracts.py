from collections.abc import Sequence
from typing import Protocol

from text_to_bi.superset_text_to_bi.common.base_exceptions import ServiceUnavailableError


class EmbeddingUnavailable(ServiceUnavailableError):
    abstract = False
    code = "embedding_unavailable"
    message = "Không thể tạo embedding."


class EmbeddingModel(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...

    def close(self) -> None: ...
