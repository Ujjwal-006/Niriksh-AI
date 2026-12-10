import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.core.config import get_settings
from app.schemas.domain import (
    PreloadedQAMatchOut,
    RAGCitationOut,
    RAGConflictOut,
    RAGQueryRequest,
    RAGQueryResponse,
)
from app.services.copilot.llm_adapter import generate_hybrid_rag_answer
from app.services.rag.retrieval import query_knowledge_base
from app.services.rag.service import save_unique_gemini_qa_candidate

router = APIRouter(prefix="/rag", tags=["rag"])


def _to_rag_response(
    result,
    answer_override: str | None = None,
    answer_source: str | None = None,
    supported_override: bool | None = None,
    suppressed_override: bool | None = None,
) -> RAGQueryResponse:
    return RAGQueryResponse(
        query=result.query,
        supported=result.supported if supported_override is None else supported_override,
        answer_suppressed=(
            result.answer_suppressed if suppressed_override is None else suppressed_override
        ),
        confidence=result.confidence,
        confidence_threshold=result.confidence_threshold,
        answer=answer_override if answer_override is not None else result.answer,
        suppression_reason=result.suppression_reason,
        embedding_provider=result.embedding_provider,
        knowledge_gap_logged=result.knowledge_gap_logged,
        knowledge_gap_id=result.knowledge_gap_id,
        conflict_detected=result.conflict_detected,
        conflicts=[
            RAGConflictOut(
                document_a_id=c.document_a_id,
                document_a_title=c.document_a_title,
                document_b_id=c.document_b_id,
                document_b_title=c.document_b_title,
                reason=c.reason,
            )
            for c in result.conflicts
        ],
        citations=[
            RAGCitationOut(
                chunk_id=cit.chunk_id,
                document_id=cit.document_id,
                doc_title=cit.doc_title,
                category=cit.category,
                file_type=cit.file_type,
                version=cit.version,
                section_title=cit.section_title,
                parent_heading=cit.parent_heading,
                clause_id=cit.clause_id,
                page_number=cit.page_number,
                snippet=cit.content,
                vector_score=cit.vector_score,
                bm25_score=cit.bm25_score,
                hybrid_score=cit.hybrid_score,
                rerank_score=cit.rerank_score,
            )
            for cit in result.citations
        ],
        match_tier=result.match_tier,
        answer_source=answer_source or result.answer_source,
        best_preloaded_score=result.best_preloaded_score,
        preloaded_matches=[
            PreloadedQAMatchOut(
                id=m.id,
                question=m.question,
                answer=m.answer,
                category=m.category,
                source=m.source,
                vector_score=m.vector_score,
                bm25_score=m.bm25_score,
                rerank_score=m.rerank_score,
            )
            for m in (result.preloaded_matches or [])
        ],
    )


def _resolve_hybrid_rag_response(db: Session, payload: RAGQueryRequest) -> RAGQueryResponse:
    settings = get_settings()
    result = query_knowledge_base(
        db=db,
        query=payload.query,
        top_k=payload.top_k,
        confidence_threshold=payload.confidence_threshold,
        log_gaps=payload.log_gaps,
        conversation_id=payload.conversation_id,
    )
    hybrid = generate_hybrid_rag_answer(
        query=payload.query,
        rag_result=result,
        allow_unique_gemini=payload.allow_unique_gemini,
        guaranteed_fallback=payload.allow_unique_gemini,
    )
    if (
        hybrid.is_unique_generated
        and hybrid.text
        and settings.HYBRID_RAG_SAVE_UNIQUE_CANDIDATES
    ):
        save_unique_gemini_qa_candidate(
            db=db,
            question=payload.query,
            answer=hybrid.text,
            category="general",
        )

    is_answered = bool(hybrid.text)
    return _to_rag_response(
        result,
        answer_override=hybrid.text,
        answer_source=hybrid.provider,
        supported_override=True if (payload.allow_unique_gemini and is_answered) else None,
        suppressed_override=False if (payload.allow_unique_gemini and is_answered) else None,
    )


@router.post("/query", response_model=RAGQueryResponse)
def rag_query(
    payload: RAGQueryRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> RAGQueryResponse:
    """Query the Hybrid RAG engine (Pre-Stored Q&A + Vector + BM25 + Reranking + Gemini)."""
    return _resolve_hybrid_rag_response(db, payload)


@router.post("/query/stream")
def rag_query_stream(
    payload: RAGQueryRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream grounded policy retrieval results and answer deltas over SSE."""
    resp_model = _resolve_hybrid_rag_response(db, payload)
    response_obj = resp_model.model_dump(mode="json")

    def _event_stream() -> Iterator[str]:
        yield (
            f"event: citations\ndata: {json.dumps({'supported': resp_model.supported, 'confidence': resp_model.confidence, 'match_tier': resp_model.match_tier, 'citations': response_obj['citations'], 'preloaded_matches': response_obj['preloaded_matches']})}\n\n"
        )
        answer_text = response_obj["answer"] or resp_model.suppression_reason or ""
        words = answer_text.split(" ")
        step = max(3, len(words) // 5)
        for idx in range(0, len(words), step):
            chunk = " ".join(words[idx : idx + step])
            yield f"event: token\ndata: {json.dumps({'delta': chunk + ' '})}\n\n"
        yield f"event: done\ndata: {json.dumps(response_obj)}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")
