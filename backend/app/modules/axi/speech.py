import asyncio
import base64
import binascii
import wave
from collections import deque
from dataclasses import dataclass, field
from io import BytesIO
from time import monotonic
from typing import Literal, Protocol
from unicodedata import normalize

import httpx
from fastapi import Request
from pydantic import BaseModel, Field, ValidationError

from app.core.errors import AppError

Language = Literal["en-IN", "ml-IN"]
SpeechDecision = Literal["CONFIRM", "REJECT"]
SARVAM_URL = "https://api.sarvam.ai"
MAX_AUDIO_BYTES = 600_000
MAX_AUDIO_SECONDS = 12

PHRASES: dict[str, SpeechDecision] = {
    "confirm assignment": "CONFIRM",
    "അസൈൻമെന്റ് സ്ഥിരീകരിക്കൂ": "CONFIRM",
    "assignment സ്ഥിരീകരിക്കൂ": "CONFIRM",
    "assignment confirm ചെയ്യൂ": "CONFIRM",
    "reject assignment": "REJECT",
    "അസൈൻമെന്റ് വേണ്ട": "REJECT",
    "assignment cancel ചെയ്യൂ": "REJECT",
}


def speech_decision(transcript: str) -> SpeechDecision | None:
    plain = normalize("NFC", transcript).casefold().strip().rstrip(".!?…")
    return PHRASES.get(" ".join(plain.split()))


async def read_wav(request: Request) -> bytes:
    if request.headers.get("content-type", "").split(";", 1)[0].lower() not in (
        "audio/wav",
        "audio/x-wav",
    ):
        raise AppError(
            415, "AXI_AUDIO_FORMAT", "Send a mono, 16-bit PCM WAV recording."
        )
    audio = bytearray()
    try:
        async with asyncio.timeout(16):
            async for chunk in request.stream():
                if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
                    raise AppError(
                        413,
                        "AXI_AUDIO_TOO_LARGE",
                        "The recording exceeds the audio size limit.",
                    )
                audio.extend(chunk)
    except TimeoutError:
        raise AppError(
            408, "AXI_AUDIO_UPLOAD_TIMEOUT", "The recording upload timed out."
        ) from None
    try:
        with wave.open(BytesIO(audio), "rb") as source:
            rate, frames = source.getframerate(), source.getnframes()
            if (
                source.getnchannels() != 1
                or source.getsampwidth() != 2
                or not 8000 <= rate <= 24000
            ):
                raise ValueError
            if not 0 < frames <= MAX_AUDIO_SECONDS * rate:
                raise ValueError
            pcm = source.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError
        clean = BytesIO()
        with wave.open(clean, "wb") as output:
            output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            output.writeframes(pcm)
        return clean.getvalue()
    except (wave.Error, EOFError, ValueError):
        raise AppError(
            422,
            "AXI_INVALID_AUDIO",
            "Send a valid mono 16-bit WAV of up to 12 seconds.",
        ) from None


class Transcript(BaseModel):
    transcript: str = Field(max_length=2000)
    language_code: str | None = None


class AudioPayload(BaseModel):
    audios: list[str] = Field(min_length=1, max_length=1)


class SpeechProvider(Protocol):
    async def transcribe(
        self, audio: bytes, language: Language | None = None
    ) -> Transcript: ...
    async def synthesize(self, text: str, language: Language) -> bytes: ...


@dataclass
class SpeechCircuit:
    cooldown_until: float = 0
    failures: int = 0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= 3:
            self.cooldown_until = monotonic() + 30


@dataclass
class SarvamProvider:
    client: httpx.AsyncClient
    api_key: str = field(repr=False)
    stt: SpeechCircuit = field(default_factory=SpeechCircuit)
    tts: SpeechCircuit = field(default_factory=SpeechCircuit)

    async def post(self, path: str, circuit: SpeechCircuit, **kwargs) -> bytes:
        if monotonic() < circuit.cooldown_until:
            raise AppError(
                503,
                "AXI_SPEECH_COOLDOWN",
                "The speech provider is cooling down.",
                retryable=True,
            )
        try:
            async with asyncio.timeout(11):
                response = await self.client.post(
                    f"{SARVAM_URL}/{path}",
                    headers={"api-subscription-key": self.api_key},
                    timeout=10,
                    **kwargs,
                )
        except (TimeoutError, httpx.TimeoutException):
            circuit.record_failure()
            raise AppError(
                504,
                "AXI_SPEECH_TIMEOUT",
                "The speech provider timed out.",
                retryable=True,
            ) from None
        except httpx.RequestError:
            circuit.record_failure()
            raise AppError(
                503,
                "AXI_SPEECH_UNAVAILABLE",
                "The speech provider is unavailable.",
                retryable=True,
            ) from None
        if response.status_code == 429:
            retry_after = response.headers.get("retry-after", "")
            delay = (
                int(retry_after)
                if retry_after.isascii()
                and retry_after.isdigit()
                and len(retry_after) <= 5
                else 60
            )
            circuit.cooldown_until = monotonic() + max(1, min(delay, 3600))
            raise AppError(
                429,
                "AXI_SPEECH_RATE_LIMIT",
                "The speech provider rate limit was reached.",
                retryable=True,
            )
        if response.status_code in (401, 403, 402):
            circuit.cooldown_until = monotonic() + 60
            raise AppError(
                503,
                "AXI_SPEECH_UNAVAILABLE",
                "The speech provider rejected its credentials or quota.",
            )
        if response.status_code >= 500:
            circuit.record_failure()
            raise AppError(
                503,
                "AXI_SPEECH_UNAVAILABLE",
                "The speech provider is unavailable.",
                retryable=True,
            )
        if not response.is_success:
            raise AppError(
                502,
                "AXI_SPEECH_PROVIDER_RESPONSE",
                "The speech provider rejected the request.",
            )
        return response.content

    async def transcribe(
        self, audio: bytes, language: Language | None = None
    ) -> Transcript:
        raw = await self.post(
            "speech-to-text",
            self.stt,
            files={"file": ("clip.wav", audio, "audio/wav")},
            data={
                "model": "saaras:v4",
                "mode": "transcribe" if language == "en-IN" else "codemix",
                "language_code": language or "unknown",
            },
        )
        try:
            result = Transcript.model_validate_json(raw)
        except ValidationError:
            self.stt.record_failure()
            raise AppError(
                502,
                "AXI_SPEECH_PROVIDER_RESPONSE",
                "The speech provider returned invalid text.",
            ) from None
        self.stt.failures = 0
        return result

    async def synthesize(self, text: str, language: Language) -> bytes:
        raw = await self.post(
            "text-to-speech",
            self.tts,
            json={
                "text": text,
                "language_code": language,
                "model": "bulbul:v3",
                "output_audio_codec": "wav",
                "speech_sample_rate": 16000,
            },
        )
        try:
            audio = base64.b64decode(
                AudioPayload.model_validate_json(raw).audios[0], validate=True
            )
            if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
                raise ValueError
        except (ValidationError, binascii.Error, ValueError):
            self.tts.record_failure()
            raise AppError(
                502,
                "AXI_SPEECH_PROVIDER_RESPONSE",
                "The speech provider returned invalid audio.",
            ) from None
        self.tts.failures = 0
        return audio


class SpeechService:
    def __init__(self, provider: SpeechProvider | None, calls_per_minute: int):
        self.provider = provider
        self.calls_per_minute = calls_per_minute
        self.calls: deque[float] = deque()
        self.lock = asyncio.Lock()

    async def call(self, operation, *args):
        if self.lock.locked():
            raise AppError(
                409,
                "AXI_SPEECH_BUSY",
                "Another speech request is in progress.",
                retryable=True,
            )
        async with self.lock:
            now = monotonic()
            while self.calls and self.calls[0] <= now - 60:
                self.calls.popleft()
            if len(self.calls) >= self.calls_per_minute:
                raise AppError(
                    429,
                    "AXI_SPEECH_LIMIT",
                    "The speech request limit was reached.",
                    retryable=True,
                )
            self.calls.append(now)
            try:
                async with asyncio.timeout(12):
                    return await operation(*args)
            except TimeoutError:
                raise AppError(
                    504,
                    "AXI_SPEECH_TIMEOUT",
                    "The speech provider timed out.",
                    retryable=True,
                ) from None
