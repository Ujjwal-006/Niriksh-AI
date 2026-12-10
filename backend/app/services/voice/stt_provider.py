from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import io
import json
import logging
import math
import struct
from typing import Any
import wave

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class VoiceStreamError(RuntimeError):
    """Raised when an upstream streaming STT provider fails or drops unexpectedly."""


@dataclass
class STTTranscriptEvent:
    text: str
    is_final: bool
    speaker_id: int
    speaker_role: str  # "customer" | "agent"
    confidence: float
    start_ms: int
    end_ms: int
    timestamp: str
    provider: str
    sequence: int = 0
    speaker_label: str = "Customer"
    detected_language: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "is_final": self.is_final,
            "speaker_id": self.speaker_id,
            "speaker_role": self.speaker_role,
            "speaker_label": self.speaker_label,
            "confidence": round(self.confidence, 3),
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "timestamp": self.timestamp,
            "provider": self.provider,
            "sequence": self.sequence,
            "detected_language": self.detected_language,
        }


@dataclass
class VoiceSessionMetrics:
    bytes_received: int = 0
    chunks_received: int = 0
    dropped_chunks: int = 0
    buffered_chunks: int = 0
    duration_ms: int = 0
    interruption_count: int = 0
    provider_mode: str = "dev_fallback_stt"


class SpeakerDiarizer:
    """Attribute Deepgram / STT speaker indices or dual roles to customer vs agent."""

    def __init__(self, speaker_mode: str = "auto") -> None:
        self.speaker_mode = speaker_mode
        self._speaker_map: dict[int, str] = {0: "customer", 1: "agent"}

    def set_mode(self, speaker_mode: str) -> None:
        if speaker_mode in ("auto", "customer", "agent"):
            self.speaker_mode = speaker_mode

    def resolve(
        self,
        speaker_id: int | None = None,
        speaker_hint: str | None = None,
        text: str = "",
    ) -> tuple[int, str, str]:
        if speaker_hint in ("customer", "agent"):
            sid = 0 if speaker_hint == "customer" else 1
            return sid, speaker_hint, ("Customer" if speaker_hint == "customer" else "Agent")

        if self.speaker_mode in ("customer", "agent"):
            sid = 0 if self.speaker_mode == "customer" else 1
            return sid, self.speaker_mode, ("Customer" if self.speaker_mode == "customer" else "Agent")

        if speaker_id is not None:
            if speaker_id not in self._speaker_map:
                self._speaker_map[speaker_id] = "customer" if speaker_id % 2 == 0 else "agent"
            role = self._speaker_map[speaker_id]
            return speaker_id, role, ("Customer" if role == "customer" else "Agent")

        lower = text.lower()
        agent_markers = (
            "thank you for contacting",
            "i can help with that",
            "per our policy",
            "please verify your account",
            "i have processed",
        )
        if any(m in lower for m in agent_markers):
            return 1, "agent", "Agent"
        return 0, "customer", "Customer"


def compute_pcm16_rms_and_ms(pcm16_bytes: bytes, sample_rate: int = 16000) -> tuple[float, int]:
    """Compute normalized RMS amplitude [0..1] and duration in ms for Int16 mono PCM."""
    sample_count = len(pcm16_bytes) // 2
    if sample_count <= 0:
        return 0.0, 0
    samples = struct.unpack(f"<{sample_count}h", pcm16_bytes[: sample_count * 2])
    sq_sum = sum(s * s for s in samples)
    rms = math.sqrt(sq_sum / sample_count) / 32768.0
    duration_ms = int(round((sample_count / max(1, sample_rate)) * 1000))
    return round(rms, 4), duration_ms


def wrap_pcm16_as_wav(pcm16_bytes: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw 16kHz mono PCM16 frames in a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16_bytes)
    return buf.getvalue()


class BaseSTTProvider(ABC):
    """Provider abstraction supporting Deepgram streaming, Whisper, and dev fallback."""

    provider_name: str = "base_stt"

    def __init__(self, sample_rate: int = 16000, speaker_mode: str = "auto") -> None:
        self.sample_rate = sample_rate
        self.diarizer = SpeakerDiarizer(speaker_mode=speaker_mode)
        self.metrics = VoiceSessionMetrics(provider_mode=self.provider_name)
        self._elapsed_ms = 0
        self._last_seq = 0

    @abstractmethod
    async def start_session(self) -> None:
        """Initialize upstream streaming session if required."""

    @abstractmethod
    async def process_audio_chunk(
        self,
        pcm16_bytes: bytes,
        seq: int,
        speaker_hint: str | None = None,
        transcript_hint: str | None = None,
        is_final_hint: bool = False,
    ) -> list[STTTranscriptEvent]:
        """Consume a PCM16 audio chunk and return zero or more transcript events."""

    @abstractmethod
    async def flush_session(self) -> list[STTTranscriptEvent]:
        """Flush buffered audio at utterance end or disconnect."""

    @abstractmethod
    async def close_session(self) -> None:
        """Release underlying connections cleanly."""


class DeepgramStreamingSTTProvider(BaseSTTProvider):
    """Live Deepgram Nova-2 WebSocket streaming STT with speaker diarization."""

    provider_name = "deepgram"

    def __init__(
        self,
        api_key: str,
        model: str = "nova-2",
        sample_rate: int = 16000,
        speaker_mode: str = "auto",
    ) -> None:
        super().__init__(sample_rate=sample_rate, speaker_mode=speaker_mode)
        self.api_key = api_key
        self.model = model
        self._ws: Any = None
        self._recv_task: asyncio.Task[None] | None = None
        self._events_q: asyncio.Queue[STTTranscriptEvent] = asyncio.Queue()
        self._error: str | None = None

    async def start_session(self) -> None:
        import websockets

        url = (
            f"wss://api.deepgram.com/v1/listen"
            f"?model={self.model}&encoding=linear16&sample_rate={self.sample_rate}"
            f"&channels=1&diarize=true&interim_results=true&punctuate=true&smart_format=true"
        )
        try:
            self._ws = await websockets.connect(
                url,
                additional_headers={"Authorization": f"Token {self.api_key}"},
                open_timeout=10,
            )
        except Exception as exc:  # noqa: BLE001
            raise VoiceStreamError(f"Deepgram connection failed: {exc}") from exc

        self._recv_task = asyncio.create_task(self._receive_loop())

    async def _receive_loop(self) -> None:
        try:
            async for raw_msg in self._ws:
                if isinstance(raw_msg, bytes):
                    continue
                payload = json.loads(raw_msg)
                if payload.get("type") != "Results":
                    continue
                channel = payload.get("channel") or {}
                alts = channel.get("alternatives") or []
                if not alts:
                    continue
                alt = alts[0]
                transcript = str(alt.get("transcript") or "").strip()
                if not transcript:
                    continue
                words = alt.get("words") or []
                speaker_id = words[0].get("speaker", 0) if words else 0
                sid, role, label = self.diarizer.resolve(
                    speaker_id=speaker_id, text=transcript
                )
                start_ms = int(float(payload.get("start", 0.0)) * 1000)
                dur_ms = int(float(payload.get("duration", 0.0)) * 1000)
                await self._events_q.put(
                    STTTranscriptEvent(
                        text=transcript,
                        is_final=bool(payload.get("is_final")),
                        speaker_id=sid,
                        speaker_role=role,
                        speaker_label=label,
                        confidence=float(alt.get("confidence") or 0.9),
                        start_ms=start_ms,
                        end_ms=start_ms + dur_ms,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        provider="deepgram",
                        sequence=self._last_seq,
                    )
                )
        except Exception as exc:  # noqa: BLE001
            self._error = str(exc)

    def _drain_events(self) -> list[STTTranscriptEvent]:
        events: list[STTTranscriptEvent] = []
        while not self._events_q.empty():
            events.append(self._events_q.get_nowait())
        return events

    async def process_audio_chunk(
        self,
        pcm16_bytes: bytes,
        seq: int,
        speaker_hint: str | None = None,
        transcript_hint: str | None = None,
        is_final_hint: bool = False,
    ) -> list[STTTranscriptEvent]:
        if speaker_hint:
            self.diarizer.set_mode(speaker_hint)
        self._last_seq = seq
        self.metrics.chunks_received += 1
        self.metrics.bytes_received += len(pcm16_bytes)
        _, dur_ms = compute_pcm16_rms_and_ms(pcm16_bytes, self.sample_rate)
        self.metrics.duration_ms += dur_ms

        if self._error:
            raise VoiceStreamError(f"Deepgram stream interrupted: {self._error}")
        if self._ws is None:
            raise VoiceStreamError("Deepgram stream is not open")

        if pcm16_bytes:
            await self._ws.send(pcm16_bytes)
        await asyncio.sleep(0)
        return self._drain_events()

    async def flush_session(self) -> list[STTTranscriptEvent]:
        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "Finalize"}))
                await asyncio.sleep(0.15)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Deepgram finalize error: %s", exc)
        return self._drain_events()

    async def close_session(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "CloseStream"}))
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._recv_task is not None:
            self._recv_task.cancel()
            self._recv_task = None


class OpenAIWhisperSTTProvider(BaseSTTProvider):
    """Alternative STT engine buffering PCM16 chunks into WAV for OpenAI Whisper transcription."""

    provider_name = "openai_whisper"

    def __init__(
        self,
        api_key: str,
        sample_rate: int = 16000,
        speaker_mode: str = "auto",
    ) -> None:
        super().__init__(sample_rate=sample_rate, speaker_mode=speaker_mode)
        self.api_key = api_key
        self._buffer = bytearray()
        self._pending_speaker_hint: str | None = None

    async def start_session(self) -> None:
        self._buffer.clear()

    async def process_audio_chunk(
        self,
        pcm16_bytes: bytes,
        seq: int,
        speaker_hint: str | None = None,
        transcript_hint: str | None = None,
        is_final_hint: bool = False,
    ) -> list[STTTranscriptEvent]:
        self._last_seq = seq
        self.metrics.chunks_received += 1
        self.metrics.bytes_received += len(pcm16_bytes)
        if speaker_hint:
            self._pending_speaker_hint = speaker_hint
        self._buffer.extend(pcm16_bytes)
        rms, dur_ms = compute_pcm16_rms_and_ms(pcm16_bytes, self.sample_rate)
        self.metrics.duration_ms += dur_ms

        if not is_final_hint and len(self._buffer) < self.sample_rate * 2 * 4:
            return []
        return await self.flush_session()

    async def flush_session(self) -> list[STTTranscriptEvent]:
        if not self._buffer:
            return []
        wav_bytes = wrap_pcm16_as_wav(bytes(self._buffer), self.sample_rate)
        start_ms = self._elapsed_ms
        _, dur_ms = compute_pcm16_rms_and_ms(bytes(self._buffer), self.sample_rate)
        self._elapsed_ms += dur_ms
        self._buffer.clear()

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": ("segment.wav", wav_bytes, "audio/wav")},
                data={"model": "whisper-1"},
            )
            if resp.status_code >= 400:
                raise VoiceStreamError(
                    f"OpenAI Whisper STT error ({resp.status_code}): {resp.text[:160]}"
                )
            text_val = str(resp.json().get("text") or "").strip()

        if not text_val:
            return []
        sid, role, label = self.diarizer.resolve(
            speaker_hint=self._pending_speaker_hint, text=text_val
        )
        return [
            STTTranscriptEvent(
                text=text_val,
                is_final=True,
                speaker_id=sid,
                speaker_role=role,
                speaker_label=label,
                confidence=0.92,
                start_ms=start_ms,
                end_ms=self._elapsed_ms,
                timestamp=datetime.now(timezone.utc).isoformat(),
                provider="openai_whisper",
                sequence=self._last_seq,
            )
        ]

    async def close_session(self) -> None:
        self._buffer.clear()


class GnaniStreamingSTTProvider(BaseSTTProvider):
    """Gnani.ai Vachana Prisma v3.0 multilingual WebSocket streaming STT."""

    provider_name = "gnani"

    def __init__(
        self,
        api_key: str,
        api_base: str = "https://api.vachana.ai",
        model: str = "prisma-v3.0",
        language_code: str = "hi-IN",
        asr_format: str = "transliterate",
        sample_rate: int = 16000,
        speaker_mode: str = "auto",
    ) -> None:
        super().__init__(sample_rate=sample_rate, speaker_mode=speaker_mode)
        self.api_key = api_key
        self.api_base = api_base.rstrip("/")
        self.model = model
        self.language_code = language_code
        self.asr_format = asr_format
        self._ws: Any = None
        self._recv_task: asyncio.Task[None] | None = None
        self._events_q: asyncio.Queue[STTTranscriptEvent] = asyncio.Queue()
        self._error: str | None = None
        self._pending_speaker_hint: str | None = None

    def _ws_url(self) -> str:
        base = self.api_base
        if base.startswith("https://"):
            ws_base = "wss://" + base[len("https://") :]
        elif base.startswith("http://"):
            ws_base = "ws://" + base[len("http://") :]
        elif base.startswith("ws://") or base.startswith("wss://"):
            ws_base = base
        else:
            ws_base = f"wss://{base}"
        return f"{ws_base}/stt/v3/stream"

    async def start_session(self) -> None:
        import websockets

        headers = {
            "x-api-key-id": self.api_key,
            "model": self.model,
            "language_code": self.language_code,
            "x-sample-rate": str(self.sample_rate),
            "format": self.asr_format,
        }
        try:
            self._ws = await websockets.connect(
                self._ws_url(),
                additional_headers=headers,
                open_timeout=10,
            )
        except Exception as exc:  # noqa: BLE001
            raise VoiceStreamError(f"Gnani Prisma connection failed: {exc}") from exc

        self._recv_task = asyncio.create_task(self._receive_loop())

    async def _receive_loop(self) -> None:
        try:
            async for raw_msg in self._ws:
                if isinstance(raw_msg, bytes):
                    continue
                payload = json.loads(raw_msg)
                msg_type = payload.get("type")
                if msg_type == "error":
                    self._error = str(payload.get("message") or payload.get("detail") or "Gnani STT error")
                    continue
                if msg_type != "transcript" and not payload.get("text"):
                    continue
                transcript = str(payload.get("text") or "").strip()
                if not transcript:
                    continue
                speaker_id = payload.get("speaker")
                if isinstance(speaker_id, str) and speaker_id.isdigit():
                    speaker_id = int(speaker_id)
                elif not isinstance(speaker_id, int):
                    speaker_id = None
                sid, role, label = self.diarizer.resolve(
                    speaker_id=speaker_id,
                    speaker_hint=self._pending_speaker_hint,
                    text=transcript,
                )
                start_ms = int(float(payload.get("start_ms") or self._elapsed_ms))
                end_ms = int(float(payload.get("end_ms") or max(start_ms, self.metrics.duration_ms)))
                self._elapsed_ms = max(self._elapsed_ms, end_ms)
                lang = str(
                    payload.get("detected_language_code")
                    or payload.get("language_code")
                    or self.language_code
                )
                await self._events_q.put(
                    STTTranscriptEvent(
                        text=transcript,
                        is_final=bool(payload.get("is_final", True)),
                        speaker_id=sid,
                        speaker_role=role,
                        speaker_label=label,
                        confidence=float(payload.get("confidence") or 0.9),
                        start_ms=start_ms,
                        end_ms=end_ms,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        provider="gnani",
                        sequence=self._last_seq,
                        detected_language=lang,
                    )
                )
        except Exception as exc:  # noqa: BLE001
            self._error = str(exc)

    def _drain_events(self) -> list[STTTranscriptEvent]:
        events: list[STTTranscriptEvent] = []
        while not self._events_q.empty():
            events.append(self._events_q.get_nowait())
        return events

    async def process_audio_chunk(
        self,
        pcm16_bytes: bytes,
        seq: int,
        speaker_hint: str | None = None,
        transcript_hint: str | None = None,
        is_final_hint: bool = False,
    ) -> list[STTTranscriptEvent]:
        if speaker_hint:
            self._pending_speaker_hint = speaker_hint
            self.diarizer.set_mode(speaker_hint)
        self._last_seq = seq
        self.metrics.chunks_received += 1
        self.metrics.bytes_received += len(pcm16_bytes)
        _, dur_ms = compute_pcm16_rms_and_ms(pcm16_bytes, self.sample_rate)
        self.metrics.duration_ms += dur_ms

        if self._error:
            raise VoiceStreamError(f"Gnani Prisma stream interrupted: {self._error}")
        if self._ws is None:
            raise VoiceStreamError("Gnani Prisma stream is not open")

        if pcm16_bytes:
            await self._ws.send(pcm16_bytes)
        await asyncio.sleep(0)
        if is_final_hint:
            return await self.flush_session()
        return self._drain_events()

    async def flush_session(self) -> list[STTTranscriptEvent]:
        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "commit"}))
                await asyncio.sleep(0.15)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Gnani commit error: %s", exc)
        return self._drain_events()

    async def close_session(self) -> None:
        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "commit"}))
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        if self._recv_task is not None:
            self._recv_task.cancel()
            self._recv_task = None


class DevFallbackStreamingSTTProvider(BaseSTTProvider):
    """Explicit streaming STT fallback when DEEPGRAM_API_KEY/OPENAI_API_KEY is absent.

    Processes real PCM16 frames, measures RMS energy & duration, manages audio buffers,
    and either transcribes synthetic spoken-test metadata/JSON frames or honestly reports
    acoustic capture metrics without fabricating neural transcription.
    """

    provider_name = "dev_fallback_stt"

    def __init__(self, sample_rate: int = 16000, speaker_mode: str = "auto") -> None:
        super().__init__(sample_rate=sample_rate, speaker_mode=speaker_mode)
        self._buffer = bytearray()
        self._utterance_start_ms = 0
        self._pending_hint: str | None = None
        self._pending_speaker_hint: str | None = None

    async def start_session(self) -> None:
        self._buffer.clear()
        self._utterance_start_ms = 0

    async def process_audio_chunk(
        self,
        pcm16_bytes: bytes,
        seq: int,
        speaker_hint: str | None = None,
        transcript_hint: str | None = None,
        is_final_hint: bool = False,
    ) -> list[STTTranscriptEvent]:
        self._last_seq = seq
        self.metrics.chunks_received += 1
        self.metrics.bytes_received += len(pcm16_bytes)
        if speaker_hint:
            self._pending_speaker_hint = speaker_hint
        if transcript_hint and transcript_hint.strip():
            self._pending_hint = transcript_hint.strip()

        if len(self._buffer) == 0:
            self._utterance_start_ms = self._elapsed_ms

        self._buffer.extend(pcm16_bytes)
        rms, dur_ms = compute_pcm16_rms_and_ms(pcm16_bytes, self.sample_rate)
        self._elapsed_ms += dur_ms
        self.metrics.duration_ms = self._elapsed_ms
        self.metrics.buffered_chunks = max(0, len(self._buffer) // 2048)

        if is_final_hint:
            return await self.flush_session()

        if self._pending_hint or rms >= 0.008:
            sid, role, label = self.diarizer.resolve(
                speaker_hint=self._pending_speaker_hint,
                text=self._pending_hint or "",
            )
            interim_text = (
                self._pending_hint
                or f"[Capturing live audio frame #{seq}: {self._elapsed_ms}ms, RMS={rms:.3f}]"
            )
            return [
                STTTranscriptEvent(
                    text=interim_text,
                    is_final=False,
                    speaker_id=sid,
                    speaker_role=role,
                    speaker_label=label,
                    confidence=0.72 if self._pending_hint else 0.55,
                    start_ms=self._utterance_start_ms,
                    end_ms=self._elapsed_ms,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    provider="dev_fallback_stt",
                    sequence=seq,
                )
            ]
        return []

    async def flush_session(self) -> list[STTTranscriptEvent]:
        if len(self._buffer) == 0 and not self._pending_hint:
            return []

        rms, _ = compute_pcm16_rms_and_ms(bytes(self._buffer), self.sample_rate)
        captured_bytes = len(self._buffer)
        self._buffer.clear()
        self.metrics.buffered_chunks = 0

        text_val = self._pending_hint
        self._pending_hint = None
        if not text_val:
            if captured_bytes == 0:
                return []
            text_val = (
                f"[Voice PCM16 captured ({captured_bytes} bytes, {self._elapsed_ms}ms, "
                f"RMS={rms:.3f}) — configure DEEPGRAM_API_KEY for live neural STT]"
            )

        sid, role, label = self.diarizer.resolve(
            speaker_hint=self._pending_speaker_hint,
            text=text_val,
        )
        return [
            STTTranscriptEvent(
                text=text_val,
                is_final=True,
                speaker_id=sid,
                speaker_role=role,
                speaker_label=label,
                confidence=0.88 if not text_val.startswith("[Voice PCM16") else 0.45,
                start_ms=self._utterance_start_ms,
                end_ms=self._elapsed_ms,
                timestamp=datetime.now(timezone.utc).isoformat(),
                provider="dev_fallback_stt",
                sequence=self._last_seq,
            )
        ]

    async def close_session(self) -> None:
        self._buffer.clear()


def get_stt_provider(
    provider_override: str | None = None,
    sample_rate: int = 16000,
    speaker_mode: str = "auto",
) -> BaseSTTProvider:
    """Resolve active streaming STT engine with explicit dev fallback when API keys are absent."""
    settings = get_settings()
    mode = (provider_override or settings.STT_PROVIDER or "auto").strip().lower()

    if mode == "gnani":
        if not settings.GNANI_API_KEY.strip():
            logger.warning(
                "STT_PROVIDER=gnani requested without GNANI_API_KEY; falling back to dev_fallback_stt"
            )
            return DevFallbackStreamingSTTProvider(
                sample_rate=sample_rate, speaker_mode=speaker_mode
            )
        return GnaniStreamingSTTProvider(
            api_key=settings.GNANI_API_KEY.strip(),
            api_base=settings.GNANI_API_BASE,
            model=settings.GNANI_ASR_MODEL,
            language_code=settings.GNANI_ASR_LANGUAGE,
            asr_format=settings.GNANI_ASR_FORMAT,
            sample_rate=sample_rate,
            speaker_mode=speaker_mode,
        )

    if mode == "deepgram":
        if not settings.DEEPGRAM_API_KEY.strip():
            logger.warning(
                "STT_PROVIDER=deepgram requested without DEEPGRAM_API_KEY; falling back to dev_fallback_stt"
            )
            return DevFallbackStreamingSTTProvider(
                sample_rate=sample_rate, speaker_mode=speaker_mode
            )
        return DeepgramStreamingSTTProvider(
            api_key=settings.DEEPGRAM_API_KEY.strip(),
            model=settings.DEEPGRAM_MODEL,
            sample_rate=sample_rate,
            speaker_mode=speaker_mode,
        )

    if mode == "openai_whisper":
        if not settings.OPENAI_API_KEY.strip():
            logger.warning(
                "STT_PROVIDER=openai_whisper requested without OPENAI_API_KEY; falling back to dev_fallback_stt"
            )
            return DevFallbackStreamingSTTProvider(
                sample_rate=sample_rate, speaker_mode=speaker_mode
            )
        return OpenAIWhisperSTTProvider(
            api_key=settings.OPENAI_API_KEY.strip(),
            sample_rate=sample_rate,
            speaker_mode=speaker_mode,
        )

    if mode == "auto":
        if settings.GNANI_API_KEY.strip():
            return GnaniStreamingSTTProvider(
                api_key=settings.GNANI_API_KEY.strip(),
                api_base=settings.GNANI_API_BASE,
                model=settings.GNANI_ASR_MODEL,
                language_code=settings.GNANI_ASR_LANGUAGE,
                asr_format=settings.GNANI_ASR_FORMAT,
                sample_rate=sample_rate,
                speaker_mode=speaker_mode,
            )
        if settings.DEEPGRAM_API_KEY.strip():
            return DeepgramStreamingSTTProvider(
                api_key=settings.DEEPGRAM_API_KEY.strip(),
                model=settings.DEEPGRAM_MODEL,
                sample_rate=sample_rate,
                speaker_mode=speaker_mode,
            )
        if settings.OPENAI_API_KEY.strip():
            return OpenAIWhisperSTTProvider(
                api_key=settings.OPENAI_API_KEY.strip(),
                sample_rate=sample_rate,
                speaker_mode=speaker_mode,
            )

    return DevFallbackStreamingSTTProvider(
        sample_rate=sample_rate, speaker_mode=speaker_mode
    )
