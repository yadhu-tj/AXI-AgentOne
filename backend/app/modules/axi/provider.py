from dataclasses import dataclass, field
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
class OpenAICompatibleAdapter:
    client: httpx.AsyncClient
    api_key: str = field(repr=False)
    model: str
    endpoint: str
    sampling: dict = field(default_factory=dict)
    max_tokens: int = 800
    timeout: float = 20
    failures: int = 0
    cooldown_until: float = 0

    def options(self):
        return {"max_tokens": self.max_tokens}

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
                self.endpoint,
                follow_redirects=False,
                headers={"Authorization": f"Bearer {self.api_key}"}
                if self.api_key
                else {},
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                    **self.options(),
                    **self.sampling,
                },
                timeout=self.timeout,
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


class GroqProvider(OpenAICompatibleAdapter):
    def __init__(self, client, api_key, model, **kwargs):
        super().__init__(client, api_key, model, GROQ_ENDPOINT, **kwargs)

    def options(self):
        return {"parallel_tool_calls": False, "max_completion_tokens": self.max_tokens}


def build_provider(client, config):
    sampling = {
        key: getattr(config, "llm_" + key)
        for key in ("temperature", "top_p", "top_k")
        if getattr(config, "llm_" + key) is not None
    }
    options = dict(
        sampling=sampling,
        max_tokens=config.llm_max_tokens,
        timeout=config.llm_timeout_seconds,
    )
    if config.llm_provider == "groq":
        if not config.groq_api_key:
            return None
        if "top_k" in sampling:
            raise ValueError("LLM_TOP_K requires a compatible endpoint accepting top_k")
        return GroqProvider(
            client,
            config.groq_api_key.get_secret_value(),
            config.llm_model or config.groq_model,
            **options,
        )
    if not config.llm_base_url or not config.llm_model:
        raise ValueError("Set LLM_BASE_URL and LLM_MODEL")
    url = httpx.URL(config.llm_base_url)
    local = url.host in {"localhost", "127.0.0.1", "::1"}
    key = config.llm_api_key.get_secret_value().strip() if config.llm_api_key else ""
    if (
        not url.host
        or url.userinfo
        or url.query
        or url.fragment
        or url.scheme not in ("http", "https")
        or (not local and (url.scheme != "https" or not key))
    ):
        raise ValueError(
            "Use a clean HTTPS endpoint with LLM_API_KEY, or loopback HTTP"
        )
    return OpenAICompatibleAdapter(
        client,
        key,
        config.llm_model,
        str(url).rstrip("/") + "/chat/completions",
        **options,
    )
