from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

from text_to_bi.superset_text_to_bi.core.config import VIETNAMESE_EMBEDDING_DIMENSIONS, VIETNAMESE_EMBEDDING_MODEL

from .embedding_contracts import EmbeddingUnavailable

_load_lock = Lock()
MODEL_FILES = ("onnx/model.onnx", "onnx/model.onnx_data", "tokenizer.json")


@dataclass(frozen=True)
class LocalEmbeddingOptions:
    revision: str
    cache_dir: str = ""
    batch_size: int = 2
    max_length: int = 2048
    threads: int = 2


class SentenceEncoder(Protocol):
    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


def get_model_snapshot(options: LocalEmbeddingOptions) -> Path:
    from huggingface_hub import snapshot_download

    arguments = {
        "revision": options.revision, "cache_dir": options.cache_dir or None, "allow_patterns": list(MODEL_FILES),
    }
    try:
        snapshot = Path(snapshot_download(VIETNAMESE_EMBEDDING_MODEL, local_files_only=True, **arguments))
        if all((snapshot / name).is_file() for name in MODEL_FILES):
            return snapshot
    except FileNotFoundError:
        pass
    return Path(snapshot_download(VIETNAMESE_EMBEDDING_MODEL, **arguments))


def normalized_cls_vectors(token_embeddings: Any) -> list[list[float]]:
    import numpy as np

    embeddings = np.asarray(token_embeddings, dtype=np.float32)
    if embeddings.ndim != 3 or embeddings.shape[1] < 1 or embeddings.shape[2] != VIETNAMESE_EMBEDDING_DIMENSIONS:
        raise ValueError("Unexpected Vietnamese embedding output shape")
    # The published SentenceTransformer applies CLS pooling followed by L2 normalization.
    vectors = embeddings[:, 0, :]
    lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(vectors).all() or not np.isfinite(lengths).all() or (lengths <= 0).any():
        raise ValueError("Invalid Vietnamese embedding output")
    return (vectors / lengths).tolist()


class OnnxSentenceEncoder:
    def __init__(self, options: LocalEmbeddingOptions) -> None:
        import onnxruntime
        from tokenizers import Tokenizer

        snapshot = get_model_snapshot(options)
        session_options = onnxruntime.SessionOptions()
        session_options.intra_op_num_threads = options.threads
        session_options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(
            str(snapshot / "onnx/model.onnx"), sess_options=session_options, providers=["CPUExecutionProvider"],
        )
        self.input_names = {item.name for item in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(snapshot / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=options.max_length)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.options = options
        self.lock = Lock()

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        import numpy as np

        vectors: list[list[float]] = []
        # Bound concurrent CPU work and attention buffers shared by request threads.
        with self.lock:
            for start in range(0, len(texts), self.options.batch_size):
                batch = self.tokenizer.encode_batch(list(texts[start:start + self.options.batch_size]))
                inputs = {
                    "input_ids": np.asarray([item.ids for item in batch], dtype=np.int64),
                    "attention_mask": np.asarray([item.attention_mask for item in batch], dtype=np.int64),
                    "token_type_ids": np.asarray([item.type_ids for item in batch], dtype=np.int64),
                }
                outputs = self.session.run(None, {name: inputs[name] for name in self.input_names})
                batch_vectors = normalized_cls_vectors(outputs[0])
                if len(batch_vectors) != len(batch):
                    raise ValueError("Vietnamese embedding count mismatch")
                vectors.extend(batch_vectors)
        return vectors


@lru_cache(maxsize=1)
def _cached_encoder(options: LocalEmbeddingOptions) -> SentenceEncoder:
    return OnnxSentenceEncoder(options)


def get_sentence_encoder(options: LocalEmbeddingOptions) -> SentenceEncoder:
    # lru_cache alone can initialize the same multi-GB model twice on concurrent first use.
    with _load_lock:
        return _cached_encoder(options)


class LocalEmbedding:
    def __init__(
        self, options: LocalEmbeddingOptions,
        loader: Callable[[LocalEmbeddingOptions], SentenceEncoder] = get_sentence_encoder,
    ) -> None:
        self.options = options
        self.loader = loader

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            return self.loader(self.options).encode(texts)
        except Exception as error:
            raise EmbeddingUnavailable("Không thể tải hoặc chạy mô hình embedding local.") from error

    def close(self) -> None:
        # The process owns the shared encoder; finishing a request must not unload it.
        pass
