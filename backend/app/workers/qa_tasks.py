import uuid

from app.db.session import SessionLocal
from app.services.qa.pipeline import MAX_QA_RETRIES, run_qa_evaluation_pipeline
from app.workers.celery_app import celery_app


@celery_app.task(
    bind=True,
    name="pulsedesk.evaluate_conversation_qa",
    max_retries=MAX_QA_RETRIES,
    default_retry_delay=5,
)
def evaluate_conversation_qa_task(
    self, evaluation_id: str, job_log_id: str | None = None
) -> dict:
    """Celery worker task executing automated post-conversation QA with retry handling."""
    with SessionLocal() as db:
        ev = run_qa_evaluation_pipeline(
            db=db,
            evaluation_id=uuid.UUID(evaluation_id),
            job_log_id=uuid.UUID(job_log_id) if job_log_id else None,
        )
        if ev.evaluation_status == "failed" and self.request.retries < self.max_retries:
            raise self.retry(exc=RuntimeError(ev.error_message or "QA evaluation failed"))
        return {
            "evaluation_id": str(ev.id),
            "status": ev.evaluation_status,
            "overall_score": ev.overall_score,
        }
