import asyncio
from contextlib import contextmanager
import logging
from collections.abc import Callable, Iterator
import uuid

import anyio
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.copilot.orchestrator import (
    process_ai_auto_reply,
    should_schedule_auto_reply_for_snapshot,
)
from app.services.copilot.ws_manager import ws_manager

logger = logging.getLogger(__name__)

_pending_tasks: dict[str, asyncio.Task[None]] = {}


@contextmanager
def _open_db(
    db_override: Callable[[], Iterator[Session]] | None = None,
) -> Iterator[Session]:
    if db_override is not None:
        gen = db_override()
        override_session = next(gen)
        bind = override_session.get_bind()
        try:
            if bind is not None:
                with Session(bind=bind) as fresh_db:
                    yield fresh_db
            else:
                yield override_session
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    else:
        with SessionLocal() as db:
            yield db


def _run_auto_reply_sync(
    conversation_id: uuid.UUID,
    trigger_message_id: uuid.UUID,
    db_override: Callable[[], Iterator[Session]] | None,
) -> dict | None:
    with _open_db(db_override) as db:
        return process_ai_auto_reply(
            db=db,
            conversation_id=conversation_id,
            trigger_message_id=trigger_message_id,
        )


def cancel_auto_reply(conversation_id: uuid.UUID | str) -> None:
    """Cancel any pending auto-reply timer for the given conversation."""
    key = str(conversation_id)
    task = _pending_tasks.pop(key, None)
    if task is not None and not task.done():
        task.cancel()


def cancel_all_auto_replies() -> None:
    """Cancel all pending auto-reply timers (used on application shutdown)."""
    keys = list(_pending_tasks.keys())
    for key in keys:
        cancel_auto_reply(key)


def schedule_auto_reply(
    conversation_id: uuid.UUID,
    trigger_message_id: uuid.UUID,
    delay_seconds: float | None = None,
    db_override: Callable[[], Iterator[Session]] | None = None,
) -> None:
    """Schedule a delayed AI auto-reply, replacing any existing timer for this conversation."""
    settings = get_settings()
    if not settings.AUTO_REPLY_ENABLED:
        return

    delay = settings.AUTO_REPLY_DELAY_SECONDS if delay_seconds is None else delay_seconds
    if delay < 0:
        return

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return

    conv_key = str(conversation_id)
    cancel_auto_reply(conv_key)

    async def _delayed_worker() -> None:
        current_task = asyncio.current_task()
        try:
            await asyncio.sleep(delay)
            snapshot = await anyio.to_thread.run_sync(
                _run_auto_reply_sync,
                conversation_id,
                trigger_message_id,
                db_override,
            )
            if snapshot is not None:
                await ws_manager.broadcast(
                    conv_key,
                    {
                        "type": "snapshot",
                        "event": "ai_auto_reply",
                        "data": snapshot,
                    },
                )
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            logger.warning("Auto-reply task failed conv=%s: %s", conv_key, exc)
        finally:
            if current_task is not None and _pending_tasks.get(conv_key) is current_task:
                _pending_tasks.pop(conv_key, None)

    _pending_tasks[conv_key] = asyncio.create_task(_delayed_worker())


def maybe_schedule_auto_reply_from_snapshot(
    conversation_id: uuid.UUID,
    snapshot: dict,
    db_override: Callable[[], Iterator[Session]] | None = None,
) -> None:
    """Schedule auto-reply if the snapshot's latest turn is an eligible customer message."""
    if not should_schedule_auto_reply_for_snapshot(snapshot):
        return
    messages = snapshot.get("messages") or []
    if not messages:
        return
    last_id_raw = messages[-1].get("id")
    if not last_id_raw:
        return
    schedule_auto_reply(
        conversation_id=conversation_id,
        trigger_message_id=uuid.UUID(str(last_id_raw)),
        db_override=db_override,
    )
