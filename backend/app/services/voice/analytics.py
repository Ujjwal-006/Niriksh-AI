from typing import Any

DEAD_AIR_THRESHOLD_MS = 3000


def update_speech_analytics(
    metadata: dict[str, Any],
    speaker_role: str,
    start_ms: int,
    end_ms: int,
    detected_language: str | None = None,
) -> dict[str, Any]:
    """Update rolling Talk-to-Listen ratio, Dead-Air pauses (>3s), and detected languages."""
    analytics = dict(metadata.get("speech_analytics") or {})
    agent_ms = int(analytics.get("agent_talk_ms") or 0)
    cust_ms = int(analytics.get("customer_talk_ms") or 0)
    last_end_ms = analytics.get("last_end_ms")
    dead_air_count = int(analytics.get("dead_air_count") or 0)
    dead_air_total_ms = int(analytics.get("dead_air_total_ms") or 0)
    languages = list(analytics.get("detected_languages") or [])

    safe_start = max(0, int(start_ms))
    safe_end = max(safe_start, int(end_ms))
    turn_dur = max(100, safe_end - safe_start)

    if speaker_role == "agent":
        agent_ms += turn_dur
    else:
        cust_ms += turn_dur

    if last_end_ms is not None:
        gap = safe_start - int(last_end_ms)
        if gap > DEAD_AIR_THRESHOLD_MS:
            dead_air_count += 1
            dead_air_total_ms += gap

    if detected_language and detected_language not in languages:
        languages.append(detected_language)

    ratio = round(agent_ms / cust_ms, 2) if cust_ms > 0 else (1.0 if agent_ms > 0 else 0.0)

    return {
        "agent_talk_ms": agent_ms,
        "customer_talk_ms": cust_ms,
        "talk_to_listen_ratio": ratio,
        "dead_air_count": dead_air_count,
        "dead_air_total_ms": dead_air_total_ms,
        "last_end_ms": safe_end,
        "latest_language": detected_language or analytics.get("latest_language"),
        "detected_languages": languages,
    }
