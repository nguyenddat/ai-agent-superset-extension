import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from text_to_bi.superset_text_to_bi.agent_package import get_embedding_models, local_embeddings
from text_to_bi.superset_text_to_bi.agent_package.embedding_contracts import EmbeddingUnavailable
from text_to_bi.superset_text_to_bi.agent_package.local_embeddings import (
    LocalEmbedding,
    LocalEmbeddingOptions,
    OnnxSentenceEncoder,
    get_model_snapshot,
    get_sentence_encoder,
    normalized_cls_vectors,
)
from text_to_bi.superset_text_to_bi.core.config import VIETNAMESE_EMBEDDING_MODEL, Settings

OPTIONS = LocalEmbeddingOptions(revision="test-revision")


@pytest.fixture(autouse=True)
def clear_encoder_cache():
    local_embeddings._cached_encoder.cache_clear()
    yield
    local_embeddings._cached_encoder.cache_clear()


def test_anthropic_profile_uses_local_without_openrouter_key_or_request(monkeypatch):
    config = Settings(CHAT_PROVIDER="anthropic", ANTHROPIC_API_KEY="test", OPENROUTER_API_KEY="")
    monkeypatch.setattr(get_embedding_models, "settings", config)
    monkeypatch.setattr(get_embedding_models, "OpenAICompatibleEmbedding", lambda: pytest.fail("Remote embedding used"))
    embedding = get_embedding_models.get_embedding_model()
    assert isinstance(embedding, LocalEmbedding)
    assert config.text2sql_embedding_model == VIETNAMESE_EMBEDDING_MODEL
    assert config.text2sql_embedding_dimensions == 1024
    with pytest.raises(RuntimeError, match="local embeddings"):
        config.require_embedding_api_key()
    with pytest.raises(RuntimeError, match="no remote"):
        _ = config.embedding_base_url


def test_anthropic_profile_rejects_openrouter_even_when_its_key_is_present():
    config = Settings(CHAT_PROVIDER="anthropic", OPENROUTER_API_KEY="must-not-be-used")
    with pytest.raises(RuntimeError, match="disabled"):
        config.require_openrouter_api_key()


def test_openrouter_profile_rejects_anthropic_even_when_its_key_is_present():
    config = Settings(CHAT_PROVIDER="openrouter", ANTHROPIC_API_KEY="must-not-be-used")
    with pytest.raises(RuntimeError, match="disabled"):
        config.require_anthropic_api_key()


def test_openrouter_profile_never_loads_local_model(monkeypatch):
    config = Settings(CHAT_PROVIDER="openrouter", OPENROUTER_API_KEY="test", ANTHROPIC_API_KEY="")
    monkeypatch.setattr(get_embedding_models, "settings", config)
    monkeypatch.setattr(get_embedding_models, "LocalEmbedding", lambda *args: pytest.fail("Local model used"))
    embedding = get_embedding_models.get_embedding_model()
    try:
        assert isinstance(embedding, get_embedding_models.OpenAICompatibleEmbedding)
        assert config.text2sql_collection == "text2sql_semantics_v1"
        assert config.text2sql_embedding_dimensions == 1536
    finally:
        embedding.close()


def test_local_profile_never_reuses_openrouter_collection():
    remote = Settings(CHAT_PROVIDER="openrouter")
    local = Settings(CHAT_PROVIDER="anthropic")
    assert local.text2sql_collection != remote.text2sql_collection
    assert local.text2sql_collection.startswith(remote.text2sql_collection + "_local_")
    assert local.embedding_identity.startswith(VIETNAMESE_EMBEDDING_MODEL + "@")


@pytest.mark.parametrize("change", [{"LOCAL_EMBEDDING_REVISION": "new-revision"}, {"LOCAL_EMBEDDING_MAX_LENGTH": 512}])
def test_different_local_embedding_spaces_use_separate_collections(change):
    original = Settings(CHAT_PROVIDER="anthropic")
    updated = Settings(CHAT_PROVIDER="anthropic", **change)
    assert original.embedding_identity != updated.embedding_identity
    assert original.text2sql_collection != updated.text2sql_collection


def test_cpu_tuning_does_not_change_vector_space():
    original = Settings(CHAT_PROVIDER="anthropic")
    updated = Settings(CHAT_PROVIDER="anthropic", LOCAL_EMBEDDING_BATCH_SIZE=4, LOCAL_EMBEDDING_THREADS=4)
    assert original.text2sql_collection == updated.text2sql_collection


def test_cls_pooling_and_normalization_match_published_model():
    tokens = np.zeros((2, 3, 1024), dtype=np.float32)
    tokens[0, 0, :2] = [3, 4]
    tokens[1, 0, :2] = [4, 3]
    tokens[:, 1:, :] = 100
    vectors = np.array(normalized_cls_vectors(tokens))
    np.testing.assert_allclose(vectors[:, :2], [[0.6, 0.8], [0.8, 0.6]], atol=1e-6)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1)


@pytest.mark.parametrize("tokens", [
    np.zeros((1, 1, 1024)), np.ones((1, 1, 1536)), np.ones((1, 1024)), np.ones((1, 0, 1024)),
    np.full((1, 1, 1024), np.nan), np.full((1, 1, 1024), np.inf),
])
def test_invalid_model_outputs_are_rejected(tokens):
    with pytest.raises(ValueError):
        normalized_cls_vectors(tokens)


def test_empty_input_never_loads_model():
    embedding = LocalEmbedding(OPTIONS, loader=lambda options: pytest.fail("Unnecessary model load"))
    assert embedding.embed([]) == []
    embedding.close()


def test_closing_request_does_not_unload_process_model():
    calls = []
    encoder = SimpleNamespace(encode=lambda texts: calls.append(list(texts)) or [[1.0] * 1024 for text in texts])
    embedding = LocalEmbedding(OPTIONS, loader=lambda options: encoder)
    assert len(embedding.embed(["doanh thu"])[0]) == 1024
    embedding.close()
    assert len(embedding.embed(["lợi nhuận"])[0]) == 1024
    assert calls == [["doanh thu"], ["lợi nhuận"]]


def test_local_failure_is_reported_without_remote_fallback():
    def broken_loader(options):
        raise OSError("private filesystem details")

    with pytest.raises(EmbeddingUnavailable) as caught:
        LocalEmbedding(OPTIONS, broken_loader).embed(["doanh thu"])
    assert "private" not in str(caught.value)
    assert isinstance(caught.value.__cause__, OSError)


def test_process_model_is_shared_across_concurrent_requests(monkeypatch):
    loads = []
    encoder = object()
    monkeypatch.setattr(local_embeddings, "OnnxSentenceEncoder", lambda options: loads.append(options) or encoder)
    with ThreadPoolExecutor(max_workers=8) as executor:
        encoders = list(executor.map(get_sentence_encoder, [OPTIONS] * 16))
    assert all(item is encoder for item in encoders)
    assert loads == [OPTIONS]


def test_failed_model_initialization_can_be_retried(monkeypatch):
    loads = []
    encoder = object()

    def load(options):
        loads.append(options)
        if len(loads) == 1:
            raise OSError("transient download failure")
        return encoder

    monkeypatch.setattr(local_embeddings, "OnnxSentenceEncoder", load)
    with pytest.raises(OSError):
        get_sentence_encoder(OPTIONS)
    assert get_sentence_encoder(OPTIONS) is encoder


def test_onnx_inference_uses_cpu_batches_masks_and_max_length(monkeypatch, tmp_path):
    calls = SimpleNamespace(downloads=[], sessions=[], batches=[], feeds=[], truncation=None, padding=None)

    def snapshot_download(model, **kwargs):
        calls.downloads.append((model, kwargs))
        for name in local_embeddings.MODEL_FILES:
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return str(tmp_path)

    class Tokenizer:
        @classmethod
        def from_file(cls, path):
            assert path == str(tmp_path / "tokenizer.json")
            return cls()

        def enable_truncation(self, **kwargs):
            calls.truncation = kwargs

        def enable_padding(self, **kwargs):
            calls.padding = kwargs

        def encode_batch(self, texts):
            calls.batches.append(texts)
            return [SimpleNamespace(ids=[0, 42, 2], attention_mask=[1, 1, 1], type_ids=[0, 0, 0]) for text in texts]

    class Session:
        def __init__(self, path, **kwargs):
            calls.sessions.append((path, kwargs))

        def get_inputs(self):
            return [SimpleNamespace(name=name) for name in ("input_ids", "attention_mask")]

        def run(self, outputs, feeds):
            calls.feeds.append(feeds)
            return [np.ones((len(feeds["input_ids"]), 3, 1024), dtype=np.float32)]

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=snapshot_download))
    monkeypatch.setitem(sys.modules, "tokenizers", SimpleNamespace(Tokenizer=Tokenizer))
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        SessionOptions=SimpleNamespace, InferenceSession=Session,
    ))
    encoder = OnnxSentenceEncoder(replace(OPTIONS, batch_size=2, threads=2, max_length=512))
    vectors = encoder.encode(["một", "hai", "ba"])
    assert len(vectors) == 3 and all(len(vector) == 1024 for vector in vectors)
    assert calls.batches == [["một", "hai"], ["ba"]]
    assert calls.truncation == {"max_length": 512}
    assert calls.padding == {"pad_id": 1, "pad_token": "<pad>"}
    assert calls.downloads[0][0] == VIETNAMESE_EMBEDDING_MODEL
    assert calls.downloads[0][1]["revision"] == OPTIONS.revision
    assert calls.sessions[0][1]["providers"] == ["CPUExecutionProvider"]
    assert calls.sessions[0][1]["sess_options"].intra_op_num_threads == 2
    assert all(set(feeds) == {"input_ids", "attention_mask"} for feeds in calls.feeds)
    assert all(feeds["input_ids"].dtype == np.int64 for feeds in calls.feeds)


@pytest.mark.parametrize("cached", ["complete", "partial", "missing"])
def test_model_cache_avoids_network_unless_files_are_missing(monkeypatch, tmp_path, cached):
    calls = []
    for name in local_embeddings.MODEL_FILES:
        if cached == "complete" or (cached == "partial" and name == "tokenizer.json"):
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def snapshot_download(model, **kwargs):
        calls.append(kwargs.get("local_files_only", False))
        if cached == "missing" and kwargs.get("local_files_only"):
            raise FileNotFoundError("No cached snapshot")
        return str(tmp_path)

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=snapshot_download))
    assert get_model_snapshot(OPTIONS) == tmp_path
    assert calls == ([True] if cached == "complete" else [True, False])
