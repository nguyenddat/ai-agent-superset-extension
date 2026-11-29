from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from text_to_bi.superset_text_to_bi.core.config import Settings

from .model_errors import ChatModelError


@dataclass(frozen=True)
class ChatProvider:
    create_model: Callable[[Settings], BaseChatModel]
    structured_output_method: Literal["function_calling", "json_schema"]


def _openrouter_model(config: Settings) -> BaseChatModel:
    return ChatOpenAI(
        model=config.OPENROUTER_MODEL, api_key=config.require_openrouter_api_key(),
        base_url=config.OPENROUTER_BASE_URL, temperature=0.0, max_tokens=config.CHAT_MAX_TOKENS,
        timeout=config.CHAT_TIMEOUT_SECONDS, max_retries=config.CHAT_MAX_RETRIES,
    )


def _anthropic_model(config: Settings) -> BaseChatModel:
    # Haiku 5.5 rejects sampling parameters; keep its native adaptive thinking defaults.
    return ChatAnthropic(
        model_name=config.ANTHROPIC_MODEL, api_key=config.require_anthropic_api_key(),
        base_url=config.ANTHROPIC_BASE_URL, max_tokens=config.CHAT_MAX_TOKENS,
        timeout=config.CHAT_TIMEOUT_SECONDS, max_retries=config.CHAT_MAX_RETRIES,
    )


CHAT_PROVIDERS: Mapping[str, ChatProvider] = {
    "openrouter": ChatProvider(_openrouter_model, "function_calling"),
    "anthropic": ChatProvider(_anthropic_model, "json_schema"),
}


def get_chat_provider(config: Settings, providers: Mapping[str, ChatProvider] = CHAT_PROVIDERS) -> ChatProvider:
    try:
        return providers[config.CHAT_PROVIDER]
    except KeyError as error:
        raise ChatModelError("Chat provider is not registered") from error


def create_chat_model(config: Settings, providers: Mapping[str, ChatProvider] = CHAT_PROVIDERS) -> BaseChatModel:
    try:
        return get_chat_provider(config, providers).create_model(config)
    except RuntimeError as error:
        raise ChatModelError("Chat provider configuration is incomplete") from error
