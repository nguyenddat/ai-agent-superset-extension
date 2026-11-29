import json
from functools import lru_cache
from typing import Any, TypeVar

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from text_to_bi.superset_text_to_bi.core.config import settings

from .chat_providers import create_chat_model, get_chat_provider

Output = TypeVar("Output", bound=BaseModel)


# Failed configuration is not cached; each process shares one successfully constructed model.
@lru_cache(maxsize=1)
def get_chat_model() -> BaseChatModel:
    return create_chat_model(settings)


def structured_model(schema: type[Output]) -> Any:
    return get_chat_model().with_structured_output(schema, method=get_chat_provider(settings).structured_output_method)


def build_messages(prompt: str, context: dict[str, Any]) -> list[SystemMessage | HumanMessage]:
    return [SystemMessage(content=prompt), HumanMessage(content=json.dumps(context, ensure_ascii=False, indent=2))]
