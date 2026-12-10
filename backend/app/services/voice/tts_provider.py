import base64
from dataclasses import dataclass
import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class TTSSynthesisError(RuntimeError):
    """Raised when an upstream voice synthesis API fails."""


@dataclass
class TTSSynthesisResult:
    audio_b64: str | None
    content_type: str
    provider_mode: str
    voice: str
    language: str
    fallback_browser_speech: bool = False
    detail: str | None = None


async def synthesize_speech_with_gnani(
    text: str,
    language: str | None = None,
    voice: str | None = None,
    speed: float | None = None,
) -> TTSSynthesisResult:
    """Synthesize spoken audio using Gnani Timbre v3.0, or return explicit browser-speech fallback."""
    settings = get_settings()
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Text to synthesize cannot be empty")

    target_lang = (language or settings.GNANI_TTS_LANGUAGE or "auto").strip()
    target_voice = (voice or settings.GNANI_TTS_VOICE or "Shivani").strip()
    target_speed = float(speed if speed is not None else settings.GNANI_TTS_SPEED)

    if not settings.GNANI_API_KEY.strip():
        return TTSSynthesisResult(
            audio_b64=None,
            content_type="audio/wav",
            provider_mode="dev_fallback_browser_speech",
            voice=target_voice,
            language=target_lang,
            fallback_browser_speech=True,
            detail="GNANI_API_KEY not configured; using browser Web Speech API fallback.",
        )

    url = f"{settings.GNANI_API_BASE.rstrip('/')}/api/v1/tts/inference"
    headers = {
        "X-API-Key-ID": settings.GNANI_API_KEY.strip(),
        "Content-Type": "application/json",
    }
    payload = {
        "text": cleaned,
        "model": settings.GNANI_TTS_MODEL,
        "voice": target_voice,
        "language": target_lang,
        "audio_config": {
            "sample_rate": 48000,
            "encoding": "linear_pcm",
            "container": "wav",
        },
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise TTSSynthesisError(
                f"Gnani Timbre TTS error ({resp.status_code}): {resp.text[:180]}"
            )

        content_type = resp.headers.get("content-type", "audio/wav")
        if "application/json" in content_type:
            body = resp.json()
            raw_b64 = body.get("audio_base64") or body.get("audio") or ""
            audio_ct = str(body.get("content_type") or "audio/wav")
            return TTSSynthesisResult(
                audio_b64=raw_b64 or None,
                content_type=audio_ct,
                provider_mode="gnani_timbre_v3",
                voice=target_voice,
                language=target_lang,
                fallback_browser_speech=not bool(raw_b64),
            )

        encoded = base64.b64encode(resp.content).decode("ascii")
        return TTSSynthesisResult(
            audio_b64=encoded,
            content_type=content_type,
            provider_mode="gnani_timbre_v3",
            voice=target_voice,
            language=target_lang,
            fallback_browser_speech=False,
        )
    except TTSSynthesisError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gnani Timbre synthesis failed; reporting error cleanly: %s", exc)
        raise TTSSynthesisError(f"Gnani Timbre request failed: {exc}") from exc
