import uuid

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.knowledge import KBChunk, KnowledgeDocument, PreloadedQA
from app.models.qa import KnowledgeGap
from app.models.user import User
from app.schemas.domain import (
    KBChunkOut,
    KnowledgeDocumentCreateRequest,
    KnowledgeDocumentDetailOut,
    KnowledgeDocumentOut,
    KnowledgeGapOut,
    KnowledgeGapUpdateRequest,
    KnowledgeReindexRequest,
    KnowledgeReindexResponse,
    KnowledgeUploadResponse,
    PreloadedQABulkImportRequest,
    PreloadedQACreateRequest,
    PreloadedQAOut,
    PreloadedQAUpdateRequest,
)
from app.services.ops.audit import write_audit_log
from app.services.rag.embeddings import get_embedding_service
from app.services.rag.ingestion import DocumentValidationError, rechunk_raw_content
from app.services.rag.retrieval import invalidate_rag_cache
from app.services.rag.service import (
    _persist_chunks_for_document,
    create_or_update_preloaded_qa,
    ingest_uploaded_document,
    reindex_documents,
    seed_default_preloaded_qa,
)

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("/documents", response_model=list[KnowledgeDocumentOut])
def list_knowledge_documents(
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[KnowledgeDocumentOut]:
    docs = db.scalars(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.is_active.is_(True))
        .order_by(KnowledgeDocument.updated_at.desc())
    ).all()
    if q:
        needle = q.strip().lower()
        docs = [
            d
            for d in docs
            if needle in d.doc_title.lower()
            or needle in d.category.lower()
            or needle in d.file_type.lower()
            or needle in (d.raw_content or "").lower()
        ]
    return [KnowledgeDocumentOut.model_validate(d) for d in docs]


@router.get("/documents/{document_id}", response_model=KnowledgeDocumentDetailOut)
def get_knowledge_document_detail(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> KnowledgeDocumentDetailOut:
    doc = db.get(KnowledgeDocument, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found")

    chunks = db.scalars(
        select(KBChunk)
        .where(KBChunk.document_id == doc.id)
        .order_by(KBChunk.chunk_index.asc())
    ).all()
    base = KnowledgeDocumentOut.model_validate(doc)
    return KnowledgeDocumentDetailOut(
        **base.model_dump(),
        chunks=[KBChunkOut.model_validate(c) for c in chunks],
    )


@router.post(
    "/upload",
    response_model=KnowledgeUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge_document(
    request: Request,
    file: UploadFile = File(...),
    doc_title: str | None = Form(default=None),
    category: str = Form(default="general"),
    replace_document_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> KnowledgeUploadResponse:
    content_bytes = await file.read()
    replace_uuid: uuid.UUID | None = None
    if replace_document_id and replace_document_id.strip():
        try:
            replace_uuid = uuid.UUID(replace_document_id.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail="Invalid replace_document_id UUID"
            ) from exc

    try:
        doc, provider_mode = ingest_uploaded_document(
            db=db,
            filename=file.filename or "document.md",
            content_bytes=content_bytes,
            doc_title=doc_title,
            category=category,
            uploaded_by=current_user.id,
            content_type=file.content_type,
            replace_document_id=replace_uuid,
        )
    except DocumentValidationError as exc:
        write_audit_log(
            db=db,
            action="knowledge.upload_rejected",
            resource_type="knowledge_document",
            actor=current_user,
            status="rejected",
            ip_address=request.client.host if request.client else None,
            metadata={"filename": file.filename, "reason": str(exc)},
            commit=True,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    write_audit_log(
        db=db,
        action="knowledge.uploaded",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
        actor=current_user,
        ip_address=request.client.host if request.client else None,
        metadata={"doc_title": doc.doc_title, "version": doc.version, "chunks": doc.chunk_count},
        commit=True,
    )
    return KnowledgeUploadResponse(
        document=KnowledgeDocumentOut.model_validate(doc),
        embedding_provider=provider_mode,
    )


@router.post(
    "/documents",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_knowledge_document(
    payload: KnowledgeDocumentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> KnowledgeDocumentOut:
    """Create and immediately chunk/embed a text or markdown policy document."""
    if not payload.raw_content.strip():
        raise HTTPException(status_code=400, detail="Document content cannot be empty")

    existing = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.doc_title == payload.doc_title.strip(),
            KnowledgeDocument.is_active.is_(True),
        )
    )
    if existing is not None:
        existing.category = payload.category.strip() or existing.category
        existing.file_type = payload.file_type.strip().lower() or existing.file_type
        existing.raw_content = payload.raw_content
        existing.version += 1
        existing.uploaded_by = current_user.id
        doc = existing
    else:
        doc = KnowledgeDocument(
            doc_title=payload.doc_title.strip(),
            category=payload.category.strip() or "general",
            file_type=payload.file_type.strip().lower() or "markdown",
            source_filename=payload.source_filename,
            raw_content=payload.raw_content,
            file_size_bytes=len(payload.raw_content.encode("utf-8")),
            status="indexing",
            version=1,
            is_active=True,
            uploaded_by=current_user.id,
        )
        db.add(doc)
        db.flush()

    chunks = rechunk_raw_content(doc.raw_content, doc.file_type)
    if chunks:
        _persist_chunks_for_document(db, doc, chunks)
    else:
        doc.status = "empty"
        doc.chunk_count = 0

    db.commit()
    invalidate_rag_cache()
    db.refresh(doc)
    invalidate_rag_cache()
    return KnowledgeDocumentOut.model_validate(doc)


@router.post("/reindex", response_model=KnowledgeReindexResponse)
def reindex_knowledge_base(
    payload: KnowledgeReindexRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> KnowledgeReindexResponse:
    target_id = payload.document_id if payload else None
    docs_count, chunks_count, provider_mode = reindex_documents(db, document_id=target_id)
    if target_id is not None and docs_count == 0:
        raise HTTPException(status_code=404, detail="Target document not found")
    return KnowledgeReindexResponse(
        documents_reindexed=docs_count,
        chunks_indexed=chunks_count,
        embedding_provider=provider_mode,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_knowledge_document(
    document_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> None:
    doc = db.get(KnowledgeDocument, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    title = doc.doc_title
    db.delete(doc)
    write_audit_log(
        db=db,
        action="knowledge.deleted",
        resource_type="knowledge_document",
        resource_id=str(document_id),
        actor=current_user,
        ip_address=request.client.host if request.client else None,
        metadata={"doc_title": title},
    )
    db.commit()
    invalidate_rag_cache()


@router.get("/gaps", response_model=list[KnowledgeGapOut])
def list_knowledge_gaps(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[KnowledgeGapOut]:
    stmt = select(KnowledgeGap).order_by(
        KnowledgeGap.occurrence_count.desc(),
        KnowledgeGap.updated_at.desc(),
    )
    if status_filter:
        stmt = stmt.where(KnowledgeGap.status == status_filter)
    gaps = db.scalars(stmt).all()
    return [KnowledgeGapOut.model_validate(g) for g in gaps]


@router.patch("/gaps/{gap_id}", response_model=KnowledgeGapOut)
def update_knowledge_gap(
    gap_id: uuid.UUID,
    payload: KnowledgeGapUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> KnowledgeGapOut:
    gap = db.get(KnowledgeGap, gap_id)
    if gap is None:
        raise HTTPException(status_code=404, detail="Knowledge gap not found")
    gap.status = payload.status
    if payload.resolved_document_id is not None:
        gap.resolved_document_id = payload.resolved_document_id
    db.commit()
    invalidate_rag_cache()
    db.refresh(gap)
    return KnowledgeGapOut.model_validate(gap)


@router.get("/qa", response_model=list[PreloadedQAOut])
def list_preloaded_qa(
    q: str | None = Query(default=None),
    source: str | None = Query(default=None),
    is_approved: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[PreloadedQAOut]:
    stmt = (
        select(PreloadedQA)
        .where(PreloadedQA.is_active.is_(True))
        .order_by(PreloadedQA.is_approved.asc(), PreloadedQA.usage_count.desc(), PreloadedQA.updated_at.desc())
    )
    if source:
        stmt = stmt.where(PreloadedQA.source == source)
    if is_approved is not None:
        stmt = stmt.where(PreloadedQA.is_approved.is_(is_approved))
    items = db.scalars(stmt).all()
    if q and q.strip():
        needle = q.strip().lower()
        items = [
            it
            for it in items
            if needle in it.question.lower()
            or needle in it.answer.lower()
            or needle in it.category.lower()
            or any(needle in kw.lower() for kw in (it.keywords or []))
        ]
    return [PreloadedQAOut.model_validate(it) for it in items]


@router.post("/qa", response_model=PreloadedQAOut, status_code=status.HTTP_201_CREATED)
def create_preloaded_qa_endpoint(
    payload: PreloadedQACreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> PreloadedQAOut:
    qa = create_or_update_preloaded_qa(
        db=db,
        question=payload.question,
        answer=payload.answer,
        category=payload.category,
        keywords=payload.keywords,
        source="preloaded",
        is_approved=payload.is_approved,
        created_by=current_user.id,
    )
    return PreloadedQAOut.model_validate(qa)


@router.post("/qa/bulk", response_model=list[PreloadedQAOut], status_code=status.HTTP_201_CREATED)
def bulk_import_preloaded_qa(
    payload: PreloadedQABulkImportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> list[PreloadedQAOut]:
    created: list[PreloadedQAOut] = []
    for item in payload.items:
        qa = create_or_update_preloaded_qa(
            db=db,
            question=item.question,
            answer=item.answer,
            category=item.category,
            keywords=item.keywords,
            source="preloaded",
            is_approved=item.is_approved,
            created_by=current_user.id,
        )
        created.append(PreloadedQAOut.model_validate(qa))
    return created


@router.post("/qa/seed-defaults")
def seed_default_qa_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict:
    count = seed_default_preloaded_qa(db=db, created_by=current_user.id)
    return {"seeded": count}


@router.patch("/qa/{qa_id}", response_model=PreloadedQAOut)
def update_preloaded_qa_endpoint(
    qa_id: uuid.UUID,
    payload: PreloadedQAUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> PreloadedQAOut:
    qa = db.get(PreloadedQA, qa_id)
    if qa is None:
        raise HTTPException(status_code=404, detail="Pre-stored Q&A entry not found")

    if payload.is_active is not None:
        qa.is_active = payload.is_active

    updated = create_or_update_preloaded_qa(
        db=db,
        question=payload.question if payload.question is not None else qa.question,
        answer=payload.answer if payload.answer is not None else qa.answer,
        category=payload.category if payload.category is not None else qa.category,
        keywords=payload.keywords if payload.keywords is not None else (qa.keywords or []),
        source=qa.source,
        is_approved=payload.is_approved if payload.is_approved is not None else qa.is_approved,
        existing=qa,
    )
    return PreloadedQAOut.model_validate(updated)


@router.delete("/qa/{qa_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preloaded_qa_endpoint(
    qa_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> None:
    qa = db.get(PreloadedQA, qa_id)
    if qa is None:
        raise HTTPException(status_code=404, detail="Pre-stored Q&A entry not found")
    db.delete(qa)
    db.commit()
    invalidate_rag_cache()
