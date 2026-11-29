from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar

from anthropic import AnthropicError
from openai import OpenAIError

Parameters = ParamSpec("Parameters")
Result = TypeVar("Result")


class ChatModelError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def translate_chat_errors(function: Callable[Parameters, Result]) -> Callable[Parameters, Result]:
    @wraps(function)
    def wrapped(*args: Parameters.args, **kwargs: Parameters.kwargs) -> Result:
        try:
            return function(*args, **kwargs)
        except (AnthropicError, OpenAIError) as error:
            # Never expose SDK messages, request bodies or credentials to the caller.
            raise ChatModelError("Chat provider request failed", getattr(error, "status_code", None)) from error

    return wrapped
