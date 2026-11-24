"""Count provider-reported tokens separately for each investigation or mapping request."""

from contextlib import contextmanager
from contextvars import ContextVar

from pydantic import BaseModel


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    measured_calls: int = 0
    incomplete: bool = False

    def public(self) -> dict:
        return {**self.model_dump(),
                "total_tokens": self.prompt_tokens + self.completion_tokens}


_active: ContextVar[TokenUsage | None] = ContextVar("llm_usage", default=None)


@contextmanager
def measure_tokens(usage: TokenUsage):
    token = _active.set(usage)
    try:
        yield
    finally:
        _active.reset(token)


def record_usage(prompt: int | None, completion: int | None) -> None:
    usage = _active.get()
    if usage is None:
        return
    if prompt is None or completion is None:
        usage.incomplete = True
        return
    usage.prompt_tokens += prompt
    usage.completion_tokens += completion
    usage.measured_calls += 1
