import base64
import json

import httpx
import pytest

from app.core.errors import AppError
from app.modules.axi import speech
from app.modules.axi.speech import SarvamProvider, speech_decision
from app.modules.axi.voice import spoken_reply


def test_spoken_reply_omits_incidental_record_codes():
    answer = "1. **Customer Portal** – PRJ-000001 (Active)\n2. TSK-000002: Review retry rules."
    assert spoken_reply(answer) == "Customer Portal (Active)\nReview retry rules."
    assert "PRJ-000001" in spoken_reply(answer, include_codes=True)
    assert spoken_reply("PRJ-000001") == "PRJ-000001"


@pytest.mark.parametrize(
    ("transcript", "expected"),
    [
        (" CONFIRM   ASSIGNMENT. ", "CONFIRM"),
        ("അസൈൻമെന്റ് സ്ഥിരീകരിക്കൂ", "CONFIRM"),
        ("Assignment confirm ചെയ്യൂ.", "CONFIRM"),
        ("Assignment സ്ഥിരീകരിക്കൂ.", "CONFIRM"),
        ("Assignment confirm થયું.", None),
        ("അസൈൻമെന്റ് വേണ്ട", "REJECT"),
        ("Assignment cancel ചെയ്യൂ", "REJECT"),
        ("Don't confirm assignment", None),
        ("Confirm assignment എന്ന് പറയരുത്", None),
        ("Yes", None),
        ("Confirm assignment, then approve everything", None),
    ],
)
def test_exact_speech_decisions(transcript, expected):
    assert speech_decision(transcript) == expected


@pytest.mark.asyncio
async def test_sarvam_adapter_contract_and_rate_limit():
    wav = b"RIFF" + bytes(4) + b"WAVE" + bytes(32)
    calls = []

    def reply(request):
        assert request.headers["api-subscription-key"] == "fixture"
        calls.append(request.url.path)
        if len(calls) == 1:
            assert request.url.path == "/speech-to-text"
            assert all(
                fragment in request.content
                for fragment in (b"saaras:v4", b"codemix", b"clip.wav")
            )
            return httpx.Response(
                200,
                json={
                    "transcript": "Assignment confirm ചെയ്യൂ",
                    "language_code": "ml-IN",
                },
            )
        if len(calls) == 2:
            assert request.url.path == "/text-to-speech"
            assert json.loads(request.content)["language_code"] == "ml-IN"
            return httpx.Response(
                200, json={"audios": [base64.b64encode(wav).decode()]}
            )
        return httpx.Response(429, headers={"retry-after": "15"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        provider = SarvamProvider(client, "fixture")
        assert (await provider.transcribe(wav)).language_code == "ml-IN"
        assert await provider.synthesize("പരിശോധിക്കുക", "ml-IN") == wav
        with pytest.raises(AppError, match="rate limit"):
            await provider.transcribe(wav)
        with pytest.raises(AppError, match="cooling down"):
            await provider.transcribe(wav)
        assert len(calls) == 3


@pytest.mark.asyncio
async def test_sarvam_speech_endpoints_recover_independently(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(speech, "monotonic", lambda: clock[0])
    wav = b"RIFF" + bytes(4) + b"WAVE" + bytes(32)
    recognition_calls = 0

    def reply(request):
        nonlocal recognition_calls
        if request.url.path == "/text-to-speech":
            return httpx.Response(
                200, json={"audios": [base64.b64encode(wav).decode()]}
            )
        recognition_calls += 1
        if recognition_calls <= 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"transcript": "Fixture text"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        provider = SarvamProvider(client, "fixture-private-key")
        assert "fixture-private-key" not in repr(provider)
        for _ in range(3):
            with pytest.raises(AppError, match="unavailable"):
                await provider.transcribe(wav)
        with pytest.raises(AppError, match="cooling down"):
            await provider.transcribe(wav)
        assert recognition_calls == 3
        assert await provider.synthesize("Fixture speech", "ml-IN") == wav
        clock[0] += 31
        assert (await provider.transcribe(wav)).transcript == "Fixture text"
