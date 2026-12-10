import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import Conversation
from app.models.user import User
from app.services.copilot.orchestrator import record_agent_action
from app.services.voice.tts_provider import TTSSynthesisError, synthesize_speech_with_gnani

router = APIRouter(prefix="/voice", tags=["voice"])


class VoiceSynthesizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    language: str | None = None
    voice: str | None = None
    speed: float | None = Field(default=None, ge=0.5, le=2.0)


@router.post("/synthesize")
async def synthesize_voice_reply(
    payload: VoiceSynthesizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Synthesize spoken voice reply using Gnani Timbre v3.0 (or explicit dev speech fallback)."""
    try:
        res = await synthesize_speech_with_gnani(
            text=payload.text,
            language=payload.language,
            voice=payload.voice,
            speed=payload.speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except TTSSynthesisError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if payload.conversation_id is not None:
        conv = db.get(Conversation, payload.conversation_id)
        if conv is not None and (current_user.role != "agent" or conv.agent_id == current_user.id):
            record_agent_action(
                db=db,
                conversation_id=conv.id,
                agent_id=current_user.id,
                action_type="voice_tts_dispatched",
                payload={
                    "provider": res.provider_mode,
                    "voice": res.voice,
                    "language": res.language,
                },
            )
            db.commit()

    return {
        "audio_b64": res.audio_b64,
        "content_type": res.content_type,
        "provider_mode": res.provider_mode,
        "voice": res.voice,
        "language": res.language,
        "fallback_browser_speech": res.fallback_browser_speech,
        "detail": res.detail,
    }
