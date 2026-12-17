import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.unit_of_work import retry_transaction
from app.modules.audit.models import AuditLog
from app.modules.axi.models import AxiMessage
from app.modules.axi.service import authorize_reasoning, runtime_enabled
from app.modules.axi.sessions import owned_session, require_open
from app.modules.axi.speech import (
    Language,
    SpeechDecision,
    SpeechProvider,
    SpeechService,
    Transcript,
    read_wav,
    speech_decision,
)
from app.modules.identity.accounts import Actor
from app.modules.identity.authorization import enforce_role, mutation
from app.modules.pending_actions.models import PendingAction
from app.modules.pending_actions.schemas import ActionOutcome, PendingActionView
from app.modules.pending_actions.service import (
    confirm_locked_action,
    expire_if_due,
    lock_owned_action,
    resolve_action,
    view,
)
from app.modules.system_settings.models import SystemSetting

router = APIRouter(tags=["axi voice"])
VOICE = "AXI_VOICE_ENABLED"
CONFIRMATION = "AXI_VOICE_CONFIRMATION_ENABLED"
WINDOW = timedelta(seconds=15)
NO_STORE = {"Cache-Control": "no-store"}
RECORD_CODE = re.compile(r"\b(?:PRJ|TSK|EMP)-[0-9]{6,16}\b", re.IGNORECASE)


def spoken_reply(content: str, *, include_codes: bool = False) -> str:
    text = content.replace("**", "").strip()
    if not include_codes:
        without_codes = re.sub(
            r"\(\s*(?:PRJ|TSK|EMP)-[0-9]{6,16}\s*\)", "", text, flags=re.IGNORECASE
        )
        without_codes = re.sub(
            r"\s+[—–-]\s+(?=(?:PRJ|TSK|EMP)-[0-9]{6,16}\b)",
            " ",
            without_codes,
            flags=re.IGNORECASE,
        )
        without_codes = RECORD_CODE.sub("", without_codes)
        without_codes = re.sub(r"(^|\n)\s*(?:\d+[.)]\s*)?:\s*", r"\1", without_codes)
        without_codes = re.sub(r"[ \t]{2,}", " ", without_codes).strip()
        if re.search(r"[^\W\d_]", without_codes):
            text = without_codes
    return re.sub(r"(?m)^\s*(?:\d+[.)]|[-•])\s+", "", text).strip()


class AxiCapabilities(BaseModel):
    proposals: bool
    text: bool
    voice: bool
    voice_confirmation: bool


@router.get("/api/axi/capabilities")
async def capabilities(
    request: Request, response: Response, actor: Actor
) -> AxiCapabilities:
    enforce_role(actor, "ADMIN")
    state = request.app.state
    settings = state.settings
    async with state.database.sessions() as session:
        proposals = settings.axi_enabled and await runtime_enabled(session)
        voice_setting = await session.get(SystemSetting, VOICE)
        confirmation_setting = await session.get(SystemSetting, CONFIRMATION)
    voice = bool(
        proposals
        and settings.axi_voice_enabled
        and state.speech.provider is not None
        and (voice_setting is None or voice_setting.value is True)
    )
    response.headers.update(NO_STORE)
    return AxiCapabilities(
        proposals=proposals,
        text=proposals and state.axi.provider is not None,
        voice=voice,
        voice_confirmation=voice
        and settings.axi_voice_confirmation_enabled
        and (confirmation_setting is None or confirmation_setting.value is True),
    )


def provider_for(
    request: Request, actor: Actor, *, confirmation: bool = False
) -> SpeechProvider:
    enforce_role(actor, "ADMIN")
    settings = request.app.state.settings
    speech: SpeechService = request.app.state.speech
    if (
        not settings.axi_enabled
        or not settings.axi_voice_enabled
        or speech.provider is None
        or (confirmation and not settings.axi_voice_confirmation_enabled)
    ):
        raise AppError(
            503, "AXI_VOICE_DISABLED", "AXI voice is disabled or unconfigured."
        )
    return speech.provider


async def check_voice_switches(
    session: AsyncSession, actor: Actor, *, confirmation: bool = False
) -> None:
    await authorize_reasoning(session, actor)
    for key in (VOICE, CONFIRMATION) if confirmation else (VOICE,):
        row = await session.get(SystemSetting, key)
        if row is not None and row.value is not True:
            raise AppError(503, "AXI_VOICE_DISABLED", "AXI voice is disabled.")


class VoiceSettings(BaseModel):
    enabled: bool
    confirmation_enabled: bool


@router.put("/api/axi/voice/settings")
@retry_transaction
async def set_voice_settings(
    body: VoiceSettings, request: Request, actor: Actor
) -> VoiceSettings:
    async with mutation(request, actor, account_guard=True) as (session, user):
        for key, enabled in (
            (VOICE, body.enabled),
            (CONFIRMATION, body.confirmation_enabled),
        ):
            row = await session.get(SystemSetting, key, with_for_update=True)
            previous = row is None or row.value is True
            if previous == enabled:
                continue
            if row is None:
                row = SystemSetting(key=key)
                session.add(row)
            row.value, row.updated_by = enabled, user.id
            session.add(
                AuditLog(
                    actor_user_id=user.id,
                    action="AXI_SWITCH_CHANGED",
                    entity_type="setting",
                    entity_key=key,
                    source="MANUAL",
                    request_id=UUID(request.state.request_id),
                    old_values={"enabled": previous},
                    new_values={"enabled": enabled},
                )
            )
        return body


@router.post("/api/axi/sessions/{session_id}/voice/transcribe")
async def transcribe(
    session_id: UUID,
    request: Request,
    response: Response,
    actor: Actor,
    language: Language | None = None,
) -> Transcript:
    provider = provider_for(request, actor)
    audio = await read_wav(request)
    async with request.app.state.database.sessions() as session:
        await check_voice_switches(session, actor)
        require_open(await owned_session(session, session_id, actor))
    response.headers.update(NO_STORE)
    if language is None:
        return await request.app.state.speech.call(provider.transcribe, audio)
    return await request.app.state.speech.call(provider.transcribe, audio, language)


@router.post("/api/axi/sessions/{session_id}/messages/{message_id}/speech")
async def synthesize(
    session_id: UUID,
    message_id: UUID,
    language: Language,
    request: Request,
    actor: Actor,
) -> Response:
    provider = provider_for(request, actor)
    async with request.app.state.database.sessions() as session:
        await check_voice_switches(session, actor)
        require_open(await owned_session(session, session_id, actor))
        message = await session.scalar(
            select(AxiMessage).where(
                AxiMessage.id == message_id,
                AxiMessage.session_id == session_id,
                AxiMessage.role == "ASSISTANT",
            )
        )
        if message is None:
            raise AppError(404, "AXI_MESSAGE_NOT_FOUND", "Assistant message not found.")
        active_challenge = await session.scalar(
            select(PendingAction.id)
            .where(
                PendingAction.session_id == session_id,
                PendingAction.status == "PENDING",
                PendingAction.voice_challenge_expires_at > datetime.now(UTC),
                PendingAction.voice_challenge_used_at.is_(None),
            )
            .limit(1)
        )
        if active_challenge:
            raise AppError(
                409,
                "AXI_VOICE_LISTENING",
                "Speech playback is blocked during voice confirmation.",
            )
        prompt = None
        if RECORD_CODE.search(message.content):
            prompt = await session.scalar(
                select(AxiMessage.content)
                .where(
                    AxiMessage.session_id == session_id,
                    AxiMessage.role == "USER",
                    AxiMessage.sequence_number < message.sequence_number,
                )
                .order_by(AxiMessage.sequence_number.desc())
                .limit(1)
            )
        include_codes = bool(
            prompt
            and re.search(r"\b(?:codes?|ids?|identifiers?)\b", prompt, re.IGNORECASE)
        )
        content = spoken_reply(message.content, include_codes=include_codes)
        if not content or len(content) > 2500 or speech_decision(content) is not None:
            raise AppError(
                422,
                "AXI_MESSAGE_NOT_SPEAKABLE",
                "Use the text version of this response.",
            )
    audio = await request.app.state.speech.call(provider.synthesize, content, language)
    return Response(audio, media_type="audio/wav", headers=NO_STORE)


class VoiceChallenge(BaseModel):
    nonce: str
    expires_at: datetime


def token_hash(nonce: str) -> str:
    return sha256(nonce.encode("utf-8")).hexdigest()


@router.post("/api/pending-actions/{action_id}/voice-challenge", status_code=201)
@retry_transaction
async def issue_challenge(
    action_id: UUID, request: Request, response: Response, actor: Actor
) -> VoiceChallenge:
    provider_for(request, actor, confirmation=True)
    if request.app.state.speech.lock.locked():
        raise AppError(
            409, "AXI_SPEECH_BUSY", "Wait for speech processing and playback to finish."
        )
    async with mutation(request, actor) as (session, _):
        await check_voice_switches(session, actor, confirmation=True)
        row, action = await lock_owned_action(session, action_id, actor)
        require_open(row)
        now = datetime.now(UTC)
        if action.status != "PENDING" or action.expires_at <= now:
            raise AppError(
                409, "AXI_ACTION_NOT_PENDING", "The proposal is no longer pending."
            )
        nonce = token_urlsafe(32)
        expiry = min(now + WINDOW, action.expires_at)
        action.voice_challenge_hash = token_hash(nonce)
        action.voice_challenge_expires_at = expiry
        action.voice_challenge_used_at = None
        action.voice_challenge_auth_session_id = actor.session_id
    response.headers.update(NO_STORE)
    return VoiceChallenge(nonce=nonce, expires_at=expiry)


@dataclass(frozen=True)
class VoiceReceipt:
    digest: str
    received_at: datetime


def matching_challenge(action: PendingAction, actor: Actor, digest: str) -> bool:
    return bool(
        action.voice_challenge_hash
        and action.voice_challenge_auth_session_id == actor.session_id
        and compare_digest(action.voice_challenge_hash, digest)
    )


@retry_transaction
async def consume_challenge(
    action_id: UUID, receipt: VoiceReceipt, request: Request, actor: Actor
) -> None:
    async with mutation(request, actor) as (session, _):
        await check_voice_switches(session, actor, confirmation=True)
        row, action = await lock_owned_action(session, action_id, actor)
        require_open(row)
        if (
            action.status != "PENDING"
            or action.expires_at <= datetime.now(UTC)
            or not matching_challenge(action, actor, receipt.digest)
            or action.voice_challenge_used_at is not None
            or action.voice_challenge_expires_at is None
            or receipt.received_at >= action.voice_challenge_expires_at
        ):
            raise AppError(
                409,
                "AXI_VOICE_CHALLENGE_INVALID",
                "Start a new challenge and record again.",
            )
        action.voice_challenge_used_at = receipt.received_at


@retry_transaction
async def finish_voice(
    action_id: UUID,
    receipt: VoiceReceipt,
    decision: SpeechDecision,
    request: Request,
    actor: Actor,
) -> PendingActionView:
    request_id = UUID(request.state.request_id)
    async with mutation(request, actor) as (session, _):
        await check_voice_switches(session, actor, confirmation=True)
        row, action = await lock_owned_action(session, action_id, actor)
        if (
            not matching_challenge(action, actor, receipt.digest)
            or action.voice_challenge_used_at != receipt.received_at
        ):
            raise AppError(
                409,
                "AXI_VOICE_CHALLENGE_INVALID",
                "Start a new challenge and record again.",
            )
        if action.status != "PENDING" or expire_if_due(
            session, action, request_id, actor
        ):
            return view(action)
        if decision == "REJECT":
            action.confirmation_method = "VOICE"
            resolve_action(
                session,
                action,
                "REJECTED",
                ActionOutcome(code="PROPOSAL_REJECTED"),
                request_id,
                actor,
            )
            return view(action)
        return view(
            await confirm_locked_action(
                session, row, action, actor, request_id, method="VOICE"
            )
        )


@router.post("/api/pending-actions/{action_id}/voice-confirm")
async def voice_confirm(
    action_id: UUID,
    request: Request,
    response: Response,
    actor: Actor,
    nonce: Annotated[
        str,
        Header(
            alias="X-AXI-Voice-Challenge",
            min_length=43,
            max_length=43,
            pattern=r"^[A-Za-z0-9_-]+$",
        ),
    ],
) -> PendingActionView:
    provider = provider_for(request, actor, confirmation=True)
    audio = await read_wav(request)
    receipt = VoiceReceipt(token_hash(nonce), datetime.now(UTC))
    await consume_challenge(action_id, receipt, request, actor)
    result = await request.app.state.speech.call(provider.transcribe, audio)
    decision = speech_decision(result.transcript)
    if decision is None:
        raise AppError(
            422,
            "AXI_VOICE_PHRASE_NOT_ALLOWED",
            "Use an exact confirmation or rejection phrase, or confirm by button.",
        )
    response.headers.update(NO_STORE)
    return await finish_voice(action_id, receipt, decision, request, actor)
