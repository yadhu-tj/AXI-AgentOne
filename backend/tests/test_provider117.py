import json

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.axi.provider import GROQ_ENDPOINT, build_provider


def config(**kwargs):
    return Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://test:test@localhost/test",
        llm_provider="openai_compatible",
        llm_model="test",
        groq_api_key="never-forward",
        **kwargs,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("local", [True, False])
async def test_compatible(local):
    url = (
        "http://localhost:11434/v1/"
        if local
        else "https://inference.example.invalid/v1"
    )

    def respond(request):
        assert str(request.url) == url.rstrip("/") + "/chat/completions"
        assert request.headers.get("Authorization") == (
            None if local else "Bearer fixture"
        )
        payload = json.loads(request.content)
        assert payload["tools"] == [{"type": "function"}]
        assert payload["max_tokens"] == 321
        assert "parallel_tool_calls" not in payload
        if local:
            assert not {"temperature", "top_p", "top_k"} & payload.keys()
        else:
            assert [payload[k] for k in ("temperature", "top_p", "top_k")] == [
                0.6,
                0.95,
                20,
            ]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "x",
                                    "function": {
                                        "name": "get_report",
                                        "arguments": "{}",
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        settings = config(
            llm_base_url=url,
            llm_max_tokens=321,
            llm_api_key=None if local else "fixture",
            llm_temperature=None if local else 0.6,
            llm_top_p=None if local else 0.95,
            llm_top_k=None if local else 20,
        )
        adapter = build_provider(client, settings)
        assert (await adapter.complete([], [{"type": "function"}])).tool_calls[
            0
        ].function.name == "get_report"


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.invalid/v1",
        "https://remote.invalid/v1",
        "https://user:key@localhost/v1",
        "http://localhost/v1?token=foo",
    ],
)
def test_reject_unprotected_url(url):
    with pytest.raises(ValueError):
        build_provider(None, config(llm_base_url=url, llm_api_key=None))


def test_defaults():
    with pytest.raises(ValidationError):
        config(llm_top_p=2)
    settings = config(llm_temperature=0, llm_top_k=None)
    settings.llm_provider = "groq"
    provider = build_provider(None, settings)
    assert provider.endpoint == GROQ_ENDPOINT and provider.sampling["temperature"] == 0


@pytest.mark.asyncio
async def test_no_redirect():
    async with httpx.AsyncClient(
        follow_redirects=True,
        transport=httpx.MockTransport(
            lambda r: httpx.Response(307, headers={"location": "https://wrong.invalid"})
        ),
    ) as client:
        with pytest.raises(AppError) as error:
            await build_provider(
                client, config(llm_base_url="http://localhost/v1")
            ).complete([], [])
        assert error.value.code == "AXI_PROVIDER_REJECTED_REQUEST"
