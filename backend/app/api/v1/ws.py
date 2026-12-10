import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import logging
import time
from collections.abc import Iterator
from typing import Any
import uuid

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import jwt
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import decode_access_token
from app.db.session import SessionLocal, get_db
from app.models.conversation import Conversation
from app.models.user import User
from app.services.copilot.auto_reply import (
    cancel_auto_reply,
    maybe_schedule_auto_reply_from_snapshot,
)
from app.services.copilot.orchestrator import (
    process_agent_message,
    process_customer_message,
    record_agent_action,
    serialize_snapshot,
    transition_conversation_status,
)
from app.services.copilot.pii import redact_pii
from app.services.copilot.ws_manager import ws_manager
from app.services.ops.audit import safe_audit_log
from app.services.voice.analytics import update_speech_analytics
from app.services.voice.stt_provider import (
    STTTranscriptEvent,
    VoiceStreamError,
    get_stt_provider,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@contextmanager
def _open_ws_db(websocket: WebSocket) -> Iterator[Session]:
    """Open a DB session honoring FastAPI dependency overrides (for tests) or SessionLocal."""
    override = websocket.app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        db = next(gen)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    else:
        with SessionLocal() as db:
            yield db


def _authenticate_ws_user(websocket: WebSocket, token: str | None) -> User | None:
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload.get("sub")))
    except (jwt.PyJWTError, ValueError):
        return None

    with _open_ws_db(websocket) as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        db.expunge(user)
        return user


def _extract_ws_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip()
    return token


def _authorize_ws_sync(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    token: str | None,
) -> tuple[User | None, dict[str, Any] | None, int, str]:
    user = _authenticate_ws_user(websocket, token)
    client_ip = websocket.client.host if websocket.client else None
    if user is None:
        with _open_ws_db(websocket) as db:
            safe_audit_log(
                db=db,
                action="ws.auth_rejected",
                resource_type="conversation",
                resource_id=str(conversation_id),
                status="denied",
                ip_address=client_ip,
                metadata={"reason": "invalid_or_missing_token"},
            )
        return None, None, 1008, "Unauthorized"

    with _open_ws_db(websocket) as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            return user, None, 1008, "Conversation not found"
        if user.role == "agent" and conv.agent_id != user.id:
            safe_audit_log(
                db=db,
                action="ws.rbac_forbidden",
                resource_type="conversation",
                resource_id=str(conversation_id),
                actor=user,
                status="denied",
                ip_address=client_ip,
                metadata={"reason": "agent_not_owner"},
            )
            return user, None, 1008, "Forbidden"
        snapshot = serialize_snapshot(db, conv)
    return user, snapshot, 0, ""


def _handle_conv_message_sync(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    user: User,
    message: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    """Run synchronous DB + RAG + Copilot mutations in a worker thread off the event loop."""
    msg_type = message.get("type")
    with _open_ws_db(websocket) as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            return None, None, "Conversation no longer exists"

        if msg_type == "customer_message":
            content = str(message.get("content") or "").strip()
            if not content:
                return None, None, "Message content is required"
            threshold = float(message.get("confidence_threshold") or 0.36)
            snapshot = process_customer_message(
                db=db,
                conv=conv,
                raw_content=content,
                confidence_threshold=threshold,
            )
            return "message_created", snapshot, None

        if msg_type == "agent_message":
            content = str(message.get("content") or "").strip()
            if not content:
                return None, None, "Reply content is required"
            action_type = str(message.get("action_type") or "sent_manual_reply")
            suggestion_id = message.get("suggestion_id")
            snapshot = process_agent_message(
                db=db,
                conv=conv,
                agent_user=user,
                raw_content=content,
                action_type=action_type,
                suggestion_id=str(suggestion_id) if suggestion_id else None,
            )
            return "message_created", snapshot, None

        if msg_type == "status_change":
            target_status = str(message.get("status") or "").strip()
            snapshot = transition_conversation_status(
                db=db,
                conv=conv,
                actor=user,
                target_status=target_status,
            )
            return "conversation_status", snapshot, None

        if msg_type == "agent_action":
            action_type = str(message.get("action_type") or "agent_action")
            payload = dict(message.get("payload") or {})
            if action_type == "checklist_toggled":
                item_id = str(payload.get("item_id") or "")
                completed = bool(payload.get("completed"))
                meta = dict(conv.metadata_json or {})
                overrides = dict(meta.get("checklist_overrides") or {})
                if item_id:
                    overrides[item_id] = completed
                meta["checklist_overrides"] = overrides
                conv.metadata_json = meta
            elif action_type == "auto_reply_toggled":
                meta = dict(conv.metadata_json or {})
                meta["auto_reply_enabled"] = bool(payload.get("enabled", True))
                conv.metadata_json = meta

            record_agent_action(
                db=db,
                conversation_id=conv.id,
                agent_id=user.id,
                action_type=action_type,
                payload=payload,
            )
            db.commit()
            db.refresh(conv)
            snapshot = serialize_snapshot(db, conv)
            return "action_recorded", snapshot, None

    return None, None, f"Unknown event type: {msg_type}"


async def _emit_copilot_stream_if_present(
    conv_key: str, snapshot: dict[str, Any]
) -> None:
    """Stream copilot suggestion chunks incrementally over WebSocket before final snapshot."""
    latest = (snapshot.get("copilot") or {}).get("latest_copilot")
    if not latest or latest.get("suppressed"):
        return
    suggestions = latest.get("suggestions") or []
    if not suggestions:
        return
    lead = suggestions[0]
    text = str(lead.get("reply_text") or "")
    if not text:
        return

    words = text.split(" ")
    step = max(4, len(words) // 4)
    acc: list[str] = []
    for idx in range(0, len(words), step):
        acc.extend(words[idx : idx + step])
        await ws_manager.broadcast(
            conv_key,
            {
                "type": "copilot_stream",
                "suggestion_id": lead.get("id"),
                "title": lead.get("title"),
                "partial_text": " ".join(acc),
                "done": idx + step >= len(words),
            },
            stream_only=True,
        )


@router.websocket("/ws/conversations/{conversation_id}")
async def conversation_websocket(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
) -> None:
    token = _extract_ws_token(websocket)
    stream_copilot = websocket.query_params.get("stream_copilot") in ("1", "true", "yes")
    user, initial_snapshot, err_code, err_reason = await anyio.to_thread.run_sync(
        _authorize_ws_sync, websocket, conversation_id, token
    )
    if err_code or user is None or initial_snapshot is None:
        await websocket.close(code=err_code or 1008, reason=err_reason or "Unauthorized")
        return

    conv_key = str(conversation_id)
    await ws_manager.connect(conv_key, websocket, stream_copilot=stream_copilot)
    await websocket.send_json(
        {"type": "snapshot", "event": "connected", "data": initial_snapshot}
    )

    settings = get_settings()
    try:
        while True:
            message: dict[str, Any] = await websocket.receive_json()
            msg_type = message.get("type")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if settings.RATE_LIMIT_ENABLED:
                rl = rate_limiter.check(
                    f"ws:{user.id}", limit=settings.WS_RATE_LIMIT_MPS * 10, window_seconds=10
                )
                if not rl.allowed:
                    await websocket.send_json(
                        {"type": "error", "detail": "WebSocket rate limit exceeded"}
                    )
                    continue

            try:
                event_name, snapshot, err_detail = await anyio.to_thread.run_sync(
                    _handle_conv_message_sync, websocket, conversation_id, user, message
                )
                if err_detail:
                    await websocket.send_json({"type": "error", "detail": err_detail})
                    continue
                if snapshot is not None and event_name is not None:
                    db_override = websocket.app.dependency_overrides.get(get_db)
                    if msg_type == "customer_message":
                        maybe_schedule_auto_reply_from_snapshot(
                            conversation_id, snapshot, db_override=db_override
                        )
                    elif msg_type == "agent_message":
                        cancel_auto_reply(conversation_id)
                    elif (
                        msg_type == "status_change"
                        and (snapshot.get("conversation") or {}).get("status") != "active"
                    ):
                        cancel_auto_reply(conversation_id)
                    elif (
                        msg_type == "agent_action"
                        and message.get("action_type") == "auto_reply_toggled"
                    ):
                        enabled = bool((message.get("payload") or {}).get("enabled", True))
                        if not enabled:
                            cancel_auto_reply(conversation_id)
                        else:
                            maybe_schedule_auto_reply_from_snapshot(
                                conversation_id, snapshot, db_override=db_override
                            )

                    if event_name == "message_created":
                        await _emit_copilot_stream_if_present(conv_key, snapshot)
                    await ws_manager.broadcast(
                        conv_key,
                        {
                            "type": "snapshot",
                            "event": event_name,
                            "data": snapshot,
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                detail = getattr(exc, "detail", str(exc))
                await websocket.send_json({"type": "error", "detail": detail})
    except WebSocketDisconnect:
        ws_manager.disconnect(conv_key, websocket)
    except Exception:  # noqa: BLE001
        ws_manager.disconnect(conv_key, websocket)


def _persist_voice_lifecycle_sync(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    user: User,
    lifecycle_state: str,
    provider_name: str,
    action_type: str,
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    with _open_ws_db(websocket) as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise ValueError("Conversation not found")
        if conv.channel != "voice":
            conv.channel = "voice"
        meta = dict(conv.metadata_json or {})
        meta["voice_session_state"] = lifecycle_state
        meta["stt_provider"] = provider_name
        meta["voice_updated_at"] = datetime.now(timezone.utc).isoformat()
        if extra_meta:
            meta.update(extra_meta)
        conv.metadata_json = meta
        record_agent_action(
            db=db,
            conversation_id=conv.id,
            agent_id=user.id,
            action_type=action_type,
            payload={"voice_state": lifecycle_state, "provider": provider_name, **(extra_meta or {})},
        )
        db.commit()
        db.refresh(conv)
        return serialize_snapshot(db, conv)


def _persist_voice_transcript_sync(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    user: User,
    event: STTTranscriptEvent,
) -> dict[str, Any]:
    redacted = redact_pii(event.text).text_redacted
    with _open_ws_db(websocket) as db:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise ValueError("Conversation not found")
        if conv.channel != "voice":
            conv.channel = "voice"

        if event.speaker_role == "agent":
            snapshot = process_agent_message(
                db=db,
                conv=conv,
                agent_user=user,
                raw_content=redacted,
                action_type="voice_agent_turn",
            )
        else:
            snapshot = process_customer_message(
                db=db,
                conv=conv,
                raw_content=redacted,
            )

        # Annotate latest persisted message timestamp metadata for voice playback/diarization
        meta = dict(conv.metadata_json or {})
        voice_turns = list(meta.get("voice_transcript_segments") or [])
        voice_turns.append(
            {
                "speaker_role": event.speaker_role,
                "speaker_label": event.speaker_label,
                "text": redacted,
                "start_ms": event.start_ms,
                "end_ms": event.end_ms,
                "timestamp": event.timestamp,
                "confidence": event.confidence,
                "provider": event.provider,
                "detected_language": event.detected_language,
            }
        )
        meta["voice_transcript_segments"] = voice_turns[-100:]
        meta["speech_analytics"] = update_speech_analytics(
            meta,
            speaker_role=event.speaker_role,
            start_ms=event.start_ms,
            end_ms=event.end_ms,
            detected_language=event.detected_language,
        )
        conv.metadata_json = meta
        db.commit()
        db.refresh(conv)
        return serialize_snapshot(db, conv)


@router.websocket("/ws/voice/{conversation_id}")
async def voice_stream_websocket(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
) -> None:
    """Real-time audio streaming WebSocket (AudioWorklet PCM16 + Deepgram/Fallback STT + Diarization)."""
    token = _extract_ws_token(websocket)
    user, initial_snapshot, err_code, err_reason = await anyio.to_thread.run_sync(
        _authorize_ws_sync, websocket, conversation_id, token
    )
    if err_code or user is None or initial_snapshot is None:
        await websocket.close(code=err_code or 1008, reason=err_reason or "Unauthorized")
        return

    conv_key = str(conversation_id)
    voice_room_key = f"voice:{conv_key}"
    await ws_manager.connect(voice_room_key, websocket)

    provider_pref = websocket.query_params.get("provider")
    speaker_mode = websocket.query_params.get("speaker_mode", "auto")
    sample_rate = int(websocket.query_params.get("sample_rate") or 16000)

    stt = get_stt_provider(
        provider_override=provider_pref,
        sample_rate=sample_rate,
        speaker_mode=speaker_mode,
    )
    session_state = "idle"
    seq_counter = 0
    settings = get_settings()

    async def _broadcast_stt_events(events: list[STTTranscriptEvent]) -> None:
        for ev in events:
            ev.text = redact_pii(ev.text).text_redacted
            ev_dict = ev.to_dict()
            frame = {
                "type": "voice_transcript",
                "event": "transcript_final" if ev.is_final else "transcript_interim",
                "data": ev_dict,
            }
            await ws_manager.broadcast(voice_room_key, frame)
            await ws_manager.broadcast(conv_key, frame)

            if ev.is_final and ev.text.strip():
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_transcript_sync,
                    websocket,
                    conversation_id,
                    user,
                    ev,
                )
                if ev.speaker_role == "customer":
                    await _emit_copilot_stream_if_present(conv_key, snap)
                    maybe_schedule_auto_reply_from_snapshot(
                        conversation_id,
                        snap,
                        db_override=websocket.app.dependency_overrides.get(get_db),
                    )
                elif ev.speaker_role == "agent":
                    cancel_auto_reply(conversation_id)
                await ws_manager.broadcast(
                    conv_key,
                    {"type": "snapshot", "event": "voice_message_committed", "data": snap},
                )
                await ws_manager.broadcast(
                    voice_room_key,
                    {"type": "snapshot", "event": "voice_message_committed", "data": snap},
                )

    await websocket.send_json(
        {
            "type": "voice_ready",
            "conversation_id": conv_key,
            "provider": stt.provider_name,
            "speaker_mode": speaker_mode,
            "sample_rate": sample_rate,
            "state": session_state,
        }
    )

    try:
        while True:
            raw_ws = await websocket.receive()
            if raw_ws.get("type") == "websocket.disconnect":
                break

            if settings.RATE_LIMIT_ENABLED:
                rl = rate_limiter.check(
                    f"wsvoice:{user.id}",
                    limit=settings.WS_RATE_LIMIT_MPS * 10,
                    window_seconds=10,
                )
                if not rl.allowed:
                    stt.metrics.dropped_chunks += 1
                    await websocket.send_json(
                        {
                            "type": "voice_error",
                            "code": "rate_limited",
                            "detail": "Audio chunk rate exceeded; client should buffer and retry",
                        }
                    )
                    continue

            binary_chunk = raw_ws.get("bytes")
            if binary_chunk is not None:
                if session_state == "paused":
                    stt.metrics.buffered_chunks += 1
                    continue
                if session_state == "idle":
                    await stt.start_session()
                    session_state = "streaming"
                seq_counter += 1
                try:
                    events = await stt.process_audio_chunk(
                        pcm16_bytes=binary_chunk,
                        seq=seq_counter,
                    )
                    await _broadcast_stt_events(events)
                except VoiceStreamError as exc:
                    stt.metrics.interruption_count += 1
                    session_state = "interrupted"
                    await websocket.send_json(
                        {
                            "type": "voice_error",
                            "code": "stt_stream_interrupted",
                            "detail": str(exc),
                            "recoverable": True,
                        }
                    )
                continue

            text_payload = raw_ws.get("text")
            if not text_payload:
                continue

            import json as _json

            try:
                msg = _json.loads(text_payload)
            except ValueError:
                await websocket.send_json(
                    {"type": "voice_error", "code": "invalid_json", "detail": "Malformed control JSON"}
                )
                continue

            msg_type = msg.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "ts": time.time()})
                continue

            if msg_type == "start_voice":
                mode = str(msg.get("speaker_mode") or speaker_mode)
                stt.diarizer.set_mode(mode)
                try:
                    await stt.start_session()
                    session_state = "streaming"
                except VoiceStreamError as exc:
                    stt.metrics.interruption_count += 1
                    session_state = "interrupted"
                    await websocket.send_json(
                        {
                            "type": "voice_error",
                            "code": "stt_init_failed",
                            "detail": str(exc),
                            "recoverable": True,
                        }
                    )
                    continue
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_lifecycle_sync,
                    websocket,
                    conversation_id,
                    user,
                    session_state,
                    stt.provider_name,
                    "voice_started",
                    {"speaker_mode": mode},
                )
                await ws_manager.broadcast(
                    voice_room_key,
                    {
                        "type": "voice_lifecycle",
                        "state": session_state,
                        "provider": stt.provider_name,
                        "speaker_mode": mode,
                        "data": snap,
                    },
                )

            elif msg_type == "pause_voice":
                events = await stt.flush_session()
                await _broadcast_stt_events(events)
                session_state = "paused"
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_lifecycle_sync,
                    websocket,
                    conversation_id,
                    user,
                    session_state,
                    stt.provider_name,
                    "voice_paused",
                    None,
                )
                await ws_manager.broadcast(
                    voice_room_key,
                    {"type": "voice_lifecycle", "state": session_state, "data": snap},
                )

            elif msg_type == "resume_voice":
                session_state = "streaming"
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_lifecycle_sync,
                    websocket,
                    conversation_id,
                    user,
                    session_state,
                    stt.provider_name,
                    "voice_resumed",
                    None,
                )
                await ws_manager.broadcast(
                    voice_room_key,
                    {"type": "voice_lifecycle", "state": session_state, "data": snap},
                )

            elif msg_type == "stop_voice":
                events = await stt.flush_session()
                await _broadcast_stt_events(events)
                await stt.close_session()
                session_state = "stopped"
                metrics_dict = {
                    "bytes_received": stt.metrics.bytes_received,
                    "chunks_received": stt.metrics.chunks_received,
                    "duration_ms": stt.metrics.duration_ms,
                    "interruption_count": stt.metrics.interruption_count,
                }
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_lifecycle_sync,
                    websocket,
                    conversation_id,
                    user,
                    session_state,
                    stt.provider_name,
                    "voice_stopped",
                    metrics_dict,
                )
                await ws_manager.broadcast(
                    voice_room_key,
                    {
                        "type": "voice_lifecycle",
                        "state": session_state,
                        "metrics": metrics_dict,
                        "data": snap,
                    },
                )

            elif msg_type == "speaker_hint":
                hint = str(msg.get("speaker_mode") or "auto")
                stt.diarizer.set_mode(hint)
                await websocket.send_json(
                    {"type": "voice_ack", "event": "speaker_hint_updated", "speaker_mode": hint}
                )

            elif msg_type in ("audio_chunk", "flush_buffer"):
                if msg_type == "audio_chunk":
                    b64 = str(msg.get("audio_b64") or "")
                    pcm_bytes = base64.b64decode(b64) if b64 else b""
                    seq_val = int(msg.get("seq") or (seq_counter + 1))
                    seq_counter = max(seq_counter, seq_val)
                    if session_state == "idle":
                        await stt.start_session()
                        session_state = "streaming"
                    events = await stt.process_audio_chunk(
                        pcm16_bytes=pcm_bytes,
                        seq=seq_val,
                        speaker_hint=msg.get("speaker_role"),
                        transcript_hint=msg.get("transcript_hint"),
                        is_final_hint=bool(msg.get("is_final")),
                    )
                    await _broadcast_stt_events(events)
                else:
                    buffered_items = msg.get("chunks") or []
                    for item in buffered_items:
                        b64 = str(item.get("audio_b64") or "")
                        pcm_bytes = base64.b64decode(b64) if b64 else b""
                        seq_val = int(item.get("seq") or (seq_counter + 1))
                        seq_counter = max(seq_counter, seq_val)
                        events = await stt.process_audio_chunk(
                            pcm16_bytes=pcm_bytes,
                            seq=seq_val,
                            speaker_hint=item.get("speaker_role"),
                            transcript_hint=item.get("transcript_hint"),
                            is_final_hint=bool(item.get("is_final")),
                        )
                        await _broadcast_stt_events(events)
                    flushed = await stt.flush_session()
                    await _broadcast_stt_events(flushed)
                    await websocket.send_json(
                        {
                            "type": "voice_ack",
                            "event": "buffer_flushed",
                            "flushed_chunks": len(buffered_items),
                        }
                    )

            elif msg_type == "audio_interrupted":
                stt.metrics.interruption_count += 1
                session_state = "interrupted"
                reason = str(msg.get("reason") or "microphone_interrupted")
                snap = await anyio.to_thread.run_sync(
                    _persist_voice_lifecycle_sync,
                    websocket,
                    conversation_id,
                    user,
                    session_state,
                    stt.provider_name,
                    "voice_interrupted",
                    {"reason": reason, "interruption_count": stt.metrics.interruption_count},
                )
                await websocket.send_json(
                    {
                        "type": "voice_error",
                        "code": "audio_interrupted",
                        "detail": f"Audio input interrupted ({reason}). Buffered audio retained for recovery.",
                        "recoverable": True,
                        "data": snap,
                    }
                )
            else:
                await websocket.send_json(
                    {"type": "voice_error", "code": "unknown_event", "detail": f"Unknown event: {msg_type}"}
                )

    except WebSocketDisconnect:
        await stt.close_session()
        ws_manager.disconnect(voice_room_key, websocket)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Voice WS error conv=%s: %s", conv_key, exc)
        await stt.close_session()
        ws_manager.disconnect(voice_room_key, websocket)
