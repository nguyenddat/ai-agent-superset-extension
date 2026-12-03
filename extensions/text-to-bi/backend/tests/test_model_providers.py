import json
from collections.abc import Iterator

import httpx
import httpx2
import pytest
from anthropic import Anthropic
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.tools import tool
from openai import AuthenticationError
from pydantic import BaseModel, ValidationError

from text_to_bi.superset_text_to_bi.agent_package import get_chat_completion, get_chat_models
from text_to_bi.superset_text_to_bi.agent_package.chat_providers import ChatProvider, create_chat_model
from text_to_bi.superset_text_to_bi.agent_package.get_chat_text import get_chat_text
from text_to_bi.superset_text_to_bi.agent_package.get_embedding_models import (
    EmbeddingUnavailable,
    OpenAICompatibleEmbedding,
)
from text_to_bi.superset_text_to_bi.agent_package.model_errors import ChatModelError, translate_chat_errors
from text_to_bi.superset_text_to_bi.agent_package.tool_agent import (
    AgentPause,
    TextStream,
    ToolAgentResume,
    run_tool_agent,
)
from text_to_bi.superset_text_to_bi.core.config import Settings


class Summary(BaseModel):
    answer: str


def anthropic_model(handler):
    model = create_chat_model(Settings(CHAT_PROVIDER="anthropic", ANTHROPIC_API_KEY="anthropic-test-key"))
    transport = httpx2.MockTransport(handler)
    model._client = Anthropic(
        api_key="anthropic-test-key", http_client=httpx2.Client(transport=transport), max_retries=0,
    )
    return model


def message_response(content, stop_reason="end_turn"):
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    })


def test_anthropic_uses_native_model_without_sampling_or_openrouter_credentials():
    model = create_chat_model(Settings(
        CHAT_PROVIDER="anthropic", ANTHROPIC_API_KEY="anthropic-test-key", OPENROUTER_API_KEY="",
    ))
    assert model.model == "claude-haiku-5-5"
    assert model.temperature is None and model.top_p is None and model.top_k is None
    assert model.max_tokens == 8192


def test_openrouter_remains_available_without_anthropic_credentials():
    model = create_chat_model(Settings(
        CHAT_PROVIDER="openrouter", OPENROUTER_API_KEY="router-test-key", ANTHROPIC_API_KEY="",
        OPENROUTER_MODEL="test/model", CHAT_MAX_TOKENS=5000,
    ))
    assert model.model_name == "test/model"
    assert model.max_tokens == 5000
    assert model.openai_api_key.get_secret_value() == "router-test-key"


@pytest.mark.parametrize("task, response", [
    ("rewrite", {"rewritten_question": "Nhiệt độ Hà Nội hôm qua?"}),
    ("intent_classify", {"question_type": "T1", "business_concepts": []}),
])
def test_preprocessing_disables_thinking_without_changing_answer_model(monkeypatch, task, response):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return message_response([{"type": "text", "text": json.dumps(response, ensure_ascii=False)}])

    model = anthropic_model(handler)
    monkeypatch.setattr(get_chat_completion, "settings", Settings(CHAT_PROVIDER="anthropic"))
    monkeypatch.setattr(get_chat_completion, "get_chat_model", lambda: model)
    result = get_chat_completion.get_chat_completion(task, {"question": "Nhiệt độ Hà Nội hôm qua?"})
    assert all(result[key] == value for key, value in response.items())
    assert requests[0]["thinking"] == {"type": "disabled"}
    assert requests[0]["output_config"]["effort"] == "low"

    get_chat_text("Answer", {}, model=model)
    assert "thinking" not in requests[1]
    assert "effort" not in requests[1].get("output_config", {})


@pytest.mark.parametrize("provider", ["anthropic", "openrouter"])
def test_missing_selected_provider_key_does_not_fall_back(provider):
    with pytest.raises(ChatModelError):
        create_chat_model(Settings(CHAT_PROVIDER=provider, ANTHROPIC_API_KEY="", OPENROUTER_API_KEY=""))


def test_provider_factory_can_be_replaced_without_changing_consumers():
    expected = object()
    provider = ChatProvider(lambda config: expected, "json_schema")
    assert create_chat_model(Settings(CHAT_PROVIDER="anthropic"), {"anthropic": provider}) is expected


def test_invalid_provider_fails_configuration_validation():
    with pytest.raises(ValidationError):
        Settings(CHAT_PROVIDER="typo")


def test_anthropic_native_schema_and_content_blocks(monkeypatch):
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return message_response([{"type": "text", "text": '{"answer":"Đúng"}'}])

    model = anthropic_model(handler)
    monkeypatch.setattr(get_chat_models, "settings", Settings(CHAT_PROVIDER="anthropic"))
    monkeypatch.setattr(get_chat_models, "get_chat_model", lambda: model)
    result = get_chat_models.structured_model(Summary).invoke([HumanMessage(content="Summarize")])
    assert result == Summary(answer="Đúng")
    assert requests[0]["model"] == "claude-haiku-5-5"
    assert requests[0]["output_config"]["format"]["type"] == "json_schema"
    assert not {"temperature", "top_p", "top_k"}.intersection(requests[0])


@pytest.mark.parametrize("status", [401, 429, 500])
def test_native_anthropic_errors_are_translated(status):
    def handler(request):
        return httpx2.Response(status, json={"type": "error", "error": {
            "type": "authentication_error", "message": "private provider details",
        }})

    with pytest.raises(ChatModelError) as caught:
        get_chat_text("Answer briefly", {}, model=anthropic_model(handler))
    assert caught.value.status_code == status
    assert "private" not in str(caught.value)


def test_openai_errors_keep_status_without_exposing_provider_details():
    response = httpx.Response(401, request=httpx.Request("POST", "https://example.test"))

    @translate_chat_errors
    def request_model():
        raise AuthenticationError("private details", response=response, body=None)

    with pytest.raises(ChatModelError) as caught:
        request_model()
    assert caught.value.status_code == 401
    assert "private" not in str(caught.value)


def test_native_streaming_ignores_thinking_and_emits_text():
    events = [
        ("message_start", {"message": {
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 0},
        }}),
        ("content_block_start", {"index": 0, "content_block": {"type": "thinking", "thinking": ""}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "thinking_delta", "thinking": "internal"}}),
        ("content_block_delta", {"index": 0, "delta": {"type": "signature_delta", "signature": "test"}}),
        ("content_block_stop", {"index": 0}),
        ("content_block_start", {"index": 1, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"index": 1, "delta": {"type": "text_delta", "text": "Có 42 "}}),
        ("content_block_delta", {"index": 1, "delta": {"type": "text_delta", "text": "đơn hàng."}}),
        ("content_block_stop", {"index": 1}),
        ("message_delta", {"delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 8}}),
        ("message_stop", {}),
    ]
    payload = "".join(
        f"event: {kind}\ndata: {json.dumps({'type': kind, **body}, ensure_ascii=False)}\n\n" for kind, body in events
    )

    def handler(request):
        assert json.loads(request.content)["stream"] is True
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=payload.encode())

    deltas = []
    answer = get_chat_text("Answer", {}, deltas.append, model=anthropic_model(handler))
    assert answer == "Có 42 đơn hàng."
    assert "".join(deltas) == answer


def test_programming_errors_are_not_reported_as_provider_failures():
    @translate_chat_errors
    def request_model():
        raise ValueError("bad implementation")

    with pytest.raises(ValueError, match="bad implementation"):
        request_model()


def test_native_tool_calls_complete_round_trip():
    requests = []

    @tool(description="Read an approved metric")
    def read_metric(name: str) -> str:
        return f"{name}=42"

    def handler(request):
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return message_response([
                {"type": "text", "text": "Reading metric"},
                {"type": "tool_use", "id": "tool_1", "name": "read_metric", "input": {"name": "orders"}},
            ], "tool_use")
        return message_response([{"type": "text", "text": "Có 42 đơn hàng."}])

    result = run_tool_agent("Read metrics", {}, [read_metric], 3, model=anthropic_model(handler))
    assert result.answer == "Có 42 đơn hàng."
    tool_result = requests[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result"
    assert "orders=42" in tool_result["content"]


class ScriptedModel:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.messages = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.messages = messages
        return next(self.replies)

    def stream(self, messages) -> Iterator[AIMessageChunk]:
        self.messages = messages
        yield from next(self.replies)


def test_stream_reads_text_blocks_without_leaking_thinking():
    model = ScriptedModel([[
        AIMessageChunk(content=[{"type": "thinking", "thinking": "internal", "signature": "test"}]),
        AIMessageChunk(content=[{"type": "text", "text": "Có "}]),
        AIMessageChunk(content=[{"type": "text", "text": "42 đơn hàng."}]),
    ]])
    deltas, ends = [], []
    stream = TextStream(lambda round_, text: deltas.append(text), lambda round_, discard: ends.append(discard))
    result = run_tool_agent("Answer", {}, [], 2, model=model, on_text=stream)
    assert result.answer == "Có 42 đơn hàng."
    assert "".join(deltas) == result.answer
    assert ends == [False]


def test_pause_resume_keeps_tool_call_ids_and_anthropic_blocks():
    @tool(description="Ask the user to clarify")
    def ask_user(question: str) -> str:
        raise AgentPause({"question": question})

    pause_reply = AIMessage(
        content=[{"type": "tool_use", "id": "ask_1", "name": "ask_user", "input": {"question": "Năm nào?"}}],
        tool_calls=[{"id": "ask_1", "name": "ask_user", "args": {"question": "Năm nào?"}}],
    )
    model = ScriptedModel([pause_reply, AIMessage(content=[{"type": "text", "text": "Năm 2026."}])])
    paused = run_tool_agent("Ask", {}, [ask_user], 3, model=model)
    assert paused.pause is not None
    result = run_tool_agent("Ask", {}, [ask_user], 3, model=model, resume=ToolAgentResume(paused.pause, "2026"))
    assert result.answer == "Năm 2026."
    assert isinstance(model.messages[-1], ToolMessage) and model.messages[-1].tool_call_id == "ask_1"


def test_openrouter_embeddings_use_only_selected_provider_credentials(monkeypatch):
    from text_to_bi.superset_text_to_bi.agent_package import get_embedding_models

    settings = Settings(
        CHAT_PROVIDER="openrouter", ANTHROPIC_API_KEY="anthropic-key", OPENROUTER_API_KEY="router-key",
        OPENROUTER_BASE_URL="https://openrouter.test/v1",
    )
    monkeypatch.setattr(get_embedding_models, "settings", settings)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        embedding = OpenAICompatibleEmbedding(client=client, dimensions=2)
        assert embedding.embed(["orders"]) == [[0.1, 0.2]]
    assert str(requests[0].url) == "https://openrouter.test/v1/embeddings"
    assert requests[0].headers["Authorization"] == "Bearer router-key"


def test_embedding_defaults_preserve_existing_index_settings():
    settings = Settings(CHAT_PROVIDER="openrouter", ANTHROPIC_API_KEY="anthropic-key", OPENROUTER_API_KEY="router-key")
    assert settings.require_embedding_api_key() == "router-key"
    assert settings.embedding_base_url == settings.OPENROUTER_BASE_URL
    assert settings.TEXT2SQL_EMBEDDING_MODEL == "openai/text-embedding-3-small"
    assert settings.TEXT2SQL_EMBEDDING_DIMENSIONS == 1536


def test_anthropic_key_is_never_used_for_embeddings():
    settings = Settings(ANTHROPIC_API_KEY="anthropic-key", OPENROUTER_API_KEY="")
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        settings.require_embedding_api_key()


def test_invalid_embedding_dimensions_are_rejected():
    def handler(request):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1]}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        embedding = OpenAICompatibleEmbedding(client=client, dimensions=2, api_key="test")
        with pytest.raises(EmbeddingUnavailable):
            embedding.embed(["orders"])
