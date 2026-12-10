from collections.abc import Sequence
from typing import Any
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.knowledge import KBChunk, KnowledgeDocument, PreloadedQA
from app.services.rag.embeddings import get_embedding_service
from app.services.rag.ingestion import (
    ParsedChunk,
    rechunk_raw_content,
    validate_and_extract,
)
from app.services.rag.retrieval import invalidate_rag_cache


def _persist_chunks_for_document(
    db: Session,
    document: KnowledgeDocument,
    parsed_chunks: list[ParsedChunk],
) -> str:
    """Embed parsed chunks and replace any previous chunks for the document."""
    db.execute(delete(KBChunk).where(KBChunk.document_id == document.id))

    embedder = get_embedding_service()
    batch = embedder.embed_texts([c.content for c in parsed_chunks])

    for idx, ch in enumerate(parsed_chunks):
        db.add(
            KBChunk(
                document_id=document.id,
                chunk_index=ch.chunk_index,
                content=ch.content,
                token_count=ch.token_count,
                section_title=ch.section_title,
                parent_heading=ch.parent_heading,
                clause_id=ch.clause_id,
                page_number=ch.page_number,
                embedding=batch.vectors[idx],
                metadata_json={
                    **ch.metadata_json,
                    "doc_title": document.doc_title,
                    "version": document.version,
                    "embedding_provider": batch.provider_mode,
                },
            )
        )

    document.chunk_count = len(parsed_chunks)
    document.status = "indexed"
    return batch.provider_mode


def ingest_uploaded_document(
    db: Session,
    filename: str,
    content_bytes: bytes,
    doc_title: str | None,
    category: str,
    uploaded_by: uuid.UUID,
    content_type: str | None = None,
    replace_document_id: uuid.UUID | None = None,
) -> tuple[KnowledgeDocument, str]:
    """Validate, extract, chunk, embed, and version/replace a knowledge document."""
    ingestion = validate_and_extract(
        filename=filename,
        content_bytes=content_bytes,
        content_type=content_type,
    )

    resolved_title = (doc_title or filename.rsplit(".", 1)[0]).strip()
    existing_doc: KnowledgeDocument | None = None

    if replace_document_id is not None:
        existing_doc = db.get(KnowledgeDocument, replace_document_id)
    if existing_doc is None:
        existing_doc = db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.doc_title == resolved_title,
                KnowledgeDocument.is_active.is_(True),
            )
        )

    if existing_doc is not None:
        # Increment version and replace content + chunks cleanly
        existing_doc.doc_title = resolved_title
        existing_doc.category = category.strip() or existing_doc.category
        existing_doc.file_type = ingestion.file_type
        existing_doc.source_filename = filename
        existing_doc.raw_content = ingestion.raw_content
        existing_doc.checksum = ingestion.checksum
        existing_doc.file_size_bytes = ingestion.file_size_bytes
        existing_doc.version = existing_doc.version + 1
        existing_doc.uploaded_by = uploaded_by
        existing_doc.is_active = True
        doc = existing_doc
        db.flush()
    else:
        doc = KnowledgeDocument(
            doc_title=resolved_title,
            category=category.strip() or "general",
            file_type=ingestion.file_type,
            source_filename=filename,
            raw_content=ingestion.raw_content,
            checksum=ingestion.checksum,
            file_size_bytes=ingestion.file_size_bytes,
            status="indexing",
            version=1,
            is_active=True,
            uploaded_by=uploaded_by,
        )
        db.add(doc)
        db.flush()

    provider_mode = _persist_chunks_for_document(db, doc, ingestion.chunks)
    db.commit()
    db.refresh(doc)
    invalidate_rag_cache()
    return doc, provider_mode


def reindex_documents(
    db: Session,
    document_id: uuid.UUID | None = None,
) -> tuple[int, int, str]:
    """Re-chunk and re-embed active documents in the knowledge base."""
    stmt = select(KnowledgeDocument).where(KnowledgeDocument.is_active.is_(True))
    if document_id is not None:
        stmt = stmt.where(KnowledgeDocument.id == document_id)

    docs = db.scalars(stmt).all()
    if document_id is not None and not docs:
        return 0, 0, "none"

    total_chunks = 0
    provider_mode = "none"
    for doc in docs:
        parsed = rechunk_raw_content(doc.raw_content, doc.file_type)
        if not parsed:
            doc.status = "empty"
            doc.chunk_count = 0
            continue
        provider_mode = _persist_chunks_for_document(db, doc, parsed)
        total_chunks += len(parsed)

    db.commit()
    invalidate_rag_cache()
    return len(docs), total_chunks, provider_mode


DEFAULT_PRELOADED_QA: list[dict[str, Any]] = [
    {
        "question": "I was charged twice for my renewal. When will I get my refund?",
        "answer": (
            "Duplicate authorization charges are eligible for a full refund within 14 days "
            "once we verify your account email and the last 4 digits of the invoice. "
            "Standard settlement takes 3 to 5 business days."
        ),
        "category": "billing",
        "keywords": ["double charge", "charged twice", "duplicate", "refund", "renewal", "settlement"],
    },
    {
        "question": "My payment failed with error ERR-402. Can you reverse it instantly?",
        "answer": (
            "Error ERR-402 indicates a gateway settlement hold, so we cannot issue an instant reversal. "
            "I am escalating this to our Tier-2 billing operations team to review and release the hold."
        ),
        "category": "billing",
        "keywords": ["err-402", "error 402", "gateway", "payment failed", "chargeback", "hold"],
    },
    {
        "question": "Our uptime dropped below 99.9% last month. Are we eligible for an SLA service credit?",
        "answer": (
            "Enterprise customers experiencing monthly uptime below 99.9% qualify for a 10% service credit "
            "when requested within 30 days. Please share your workspace ID so we can verify the uptime log."
        ),
        "category": "operations",
        "keywords": ["sla", "uptime", "99.9%", "outage", "service credit", "downtime"],
    },
    {
        "question": "How do I reset my password or enable two-factor authentication (2FA)?",
        "answer": (
            "You can reset your password from Settings -> Security or via the 'Forgot Password' link on the login page. "
            "Two-factor authentication (2FA) can be enabled under Security -> Authenticator App."
        ),
        "category": "account",
        "keywords": ["password", "reset", "2fa", "two-factor", "login", "security"],
    },
    {
        "question": "Can I cancel my subscription or change my billing plan?",
        "answer": (
            "You can upgrade, downgrade, or cancel your subscription anytime from Billing -> Manage Plan. "
            "Plan changes take effect at the start of the next billing cycle unless upgrading immediately."
        ),
        "category": "billing",
        "keywords": ["cancel", "subscription", "plan", "upgrade", "downgrade", "billing"],
    },
    {
        "question": "How long does customer support take to respond or escalate urgent issues?",
        "answer": (
            "Our live support team responds immediately during active sessions, and urgent billing or outage "
            "escalations are reviewed by Tier-2 specialists within 4 business hours."
        ),
        "category": "support",
        "keywords": ["response time", "support", "escalate", "urgent", "tier-2", "hours"],
    },
]


def _qa_embedding_text(question: str, keywords: Sequence[str], answer: str) -> str:
    kw = ", ".join(k.strip() for k in keywords if k and k.strip())
    return f"Question: {question.strip()}\nKeywords: {kw}\nAnswer: {answer.strip()}"


def create_or_update_preloaded_qa(
    db: Session,
    question: str,
    answer: str,
    category: str = "general",
    keywords: Sequence[str] | None = None,
    source: str = "preloaded",
    is_approved: bool = True,
    created_by: uuid.UUID | None = None,
    existing: PreloadedQA | None = None,
) -> PreloadedQA:
    """Create or update a pre-stored Q&A pair with fresh embedding and cache invalidation."""
    kw_list = [k.strip() for k in (keywords or []) if k and k.strip()]
    embedder = get_embedding_service()
    vec = embedder.embed_texts([_qa_embedding_text(question, kw_list, answer)]).vectors[0]

    if existing is not None:
        existing.question = question.strip()
        existing.answer = answer.strip()
        existing.category = category.strip() or existing.category
        existing.keywords = kw_list
        existing.embedding = vec
        existing.is_approved = is_approved
        qa = existing
    else:
        qa = PreloadedQA(
            question=question.strip(),
            answer=answer.strip(),
            category=category.strip() or "general",
            keywords=kw_list,
            embedding=vec,
            source=source,
            is_approved=is_approved,
            is_active=True,
            created_by=created_by,
        )
        db.add(qa)

    db.commit()
    db.refresh(qa)
    invalidate_rag_cache()
    return qa


def seed_default_preloaded_qa(
    db: Session, created_by: uuid.UUID | None = None
) -> int:
    """Populate starter pre-stored Q&A pairs if none exist yet."""
    existing_any = db.scalar(select(PreloadedQA.id).limit(1))
    if existing_any is not None:
        return 0

    embedder = get_embedding_service()
    texts = [
        _qa_embedding_text(item["question"], item["keywords"], item["answer"])
        for item in DEFAULT_PRELOADED_QA
    ]
    vectors = embedder.embed_texts(texts).vectors

    for idx, item in enumerate(DEFAULT_PRELOADED_QA):
        db.add(
            PreloadedQA(
                question=item["question"],
                answer=item["answer"],
                category=item["category"],
                keywords=list(item["keywords"]),
                embedding=vectors[idx],
                source="preloaded",
                is_approved=True,
                is_active=True,
                created_by=created_by,
            )
        )
    db.commit()
    invalidate_rag_cache()
    return len(DEFAULT_PRELOADED_QA)


def save_unique_gemini_qa_candidate(
    db: Session,
    question: str,
    answer: str,
    category: str = "general",
) -> PreloadedQA | None:
    """Persist a Gemini-generated answer for a unique question as pending_review if not already saved."""
    cleaned_q = " ".join(question.strip().split())
    cleaned_a = answer.strip()
    if len(cleaned_q) < 4 or len(cleaned_a) < 8:
        return None

    existing = db.scalar(
        select(PreloadedQA).where(
            PreloadedQA.question == cleaned_q,
            PreloadedQA.is_active.is_(True),
        )
    )
    if existing is not None:
        return existing

    return create_or_update_preloaded_qa(
        db=db,
        question=cleaned_q,
        answer=cleaned_a,
        category=category or "general",
        keywords=[],
        source="gemini_generated",
        is_approved=False,
    )
