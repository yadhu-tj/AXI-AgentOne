from dataclasses import dataclass
from time import monotonic
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.errors import AppError

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class FunctionCall(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    arguments: str = Field(max_length=4000)


class ToolCall(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    function: FunctionCall


class ProviderTurn(BaseModel):
    content: str | None = Field(default=None, max_length=6000)
    tool_calls: list[ToolCall] | None = Field(default=None, max_length=10)


class ProviderChoice(BaseModel):
    message: ProviderTurn


class ProviderResponse(BaseModel):
    choices: list[ProviderChoice] = Field(min_length=1, max_length=1)


class TextProvider(Protocol):
    async def complete(
        self, messages: list[dict], tools: list[dict]
    ) -> ProviderTurn: ...


@dataclass
class GroqProvider:
    client: httpx.AsyncClient
    api_key: str
    model: str
    failures: int = 0
    cooldown_until: float = 0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= 3:
            self.cooldown_until = monotonic() + 30

    async def complete(self, messages: list[dict], tools: list[dict]) -> ProviderTurn:
        if monotonic() < self.cooldown_until:
            raise AppError(
                503,
                "AXI_PROVIDER_COOLDOWN",
                "AXI provider is cooling down.",
                retryable=True,
            )
        try:
            response = await self.client.post(
                GROQ_ENDPOINT,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                    "parallel_tool_calls": False,
                    "max_completion_tokens": 800,
                },
                timeout=20,
            )
        except httpx.TimeoutException:
            self.record_failure()
            raise AppError(
                504, "AXI_PROVIDER_TIMEOUT", "AXI provider timed out.", retryable=True
            ) from None
        except httpx.RequestError:
            self.record_failure()
            raise AppError(
                503,
                "AXI_PROVIDER_UNAVAILABLE",
                "AXI provider is unavailable.",
                retryable=True,
            ) from None
        if response.status_code == 429:
            delay = response.headers.get("retry-after", "")
            self.cooldown_until = monotonic() + (
                max(1, min(int(delay), 3600))
                if delay.isascii() and delay.isdigit() and len(delay) <= 5
                else 60
            )
            raise AppError(
                429,
                "AXI_PROVIDER_RATE_LIMIT",
                "AXI provider rate limit reached.",
                retryable=True,
            )
        if response.status_code in (401, 403):
            self.cooldown_until = monotonic() + 60
            raise AppError(
                503,
                "AXI_PROVIDER_CREDENTIALS",
                "AXI provider credentials were rejected.",
            )
        if response.status_code >= 500:
            self.record_failure()
            raise AppError(
                503,
                "AXI_PROVIDER_UNAVAILABLE",
                "AXI provider is unavailable.",
                retryable=True,
            )
        if not response.is_success:
            raise AppError(
                502,
                "AXI_PROVIDER_REJECTED_REQUEST",
                "AXI provider rejected the request.",
            )
        try:
            turn = (
                ProviderResponse.model_validate_json(response.content)
                .choices[0]
                .message
            )
        except ValidationError:
            self.record_failure()
            raise AppError(
                502,
                "AXI_PROVIDER_RESPONSE_INVALID",
                "AXI provider returned an invalid response.",
            ) from None
        self.failures = 0
        return turn
