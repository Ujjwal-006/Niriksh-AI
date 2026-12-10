from dataclasses import dataclass, field
import math
import re
import threading
import time
from typing import Any
import uuid

from rank_bm25 import BM25Okapi
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.knowledge import KBChunk, KnowledgeDocument, PreloadedQA
from app.models.qa import KnowledgeGap
from app.services.rag.embeddings import get_embedding_service

_CACHE_LOCK = threading.Lock()
_CORPUS_CACHE: dict[str, dict[str, Any]] = {}
_QA_CACHE: dict[str, dict[str, Any]] = {}
_QUERY_CACHE: dict[tuple[str, str, str, int, float], tuple[float, Any]] = {}
_CACHE_EPOCH = 0
_QUERY_CACHE_TTL_SEC = 45.0


def invalidate_rag_cache() -> None:
    """Clear in-memory BM25 & query caches whenever knowledge documents or Q&A pairs mutate."""
    global _CACHE_EPOCH
    with _CACHE_LOCK:
        _CACHE_EPOCH += 1
        _CORPUS_CACHE.clear()
        _QA_CACHE.clear()
        _QUERY_CACHE.clear()


def get_rag_cache_stats() -> dict[str, Any]:
    with _CACHE_LOCK:
        return {
            "epoch": _CACHE_EPOCH,
            "cached_corpora": len(_CORPUS_CACHE),
            "cached_queries": len(_QUERY_CACHE),
        }

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "has", "have", "how", "i", "in", "is", "it", "may", "of",
    "on", "or", "should", "that", "the", "this", "to", "was", "what", "when",
    "where", "which", "who", "will", "with", "would",
}

ERROR_CODE_RE = re.compile(r"\b[A-Z]{1,6}[-_]\d{2,6}\b")
NUMBER_UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:days?|hours?|business\s+days?|minutes?|%|percent|usd|\$)\b",
    re.IGNORECASE,
)


def tokenize_for_bm25(text_value: str) -> list[str]:
    """Tokenize preserving error codes (ERR-402), hyphenated tokens, and base words."""
    lowered = text_value.lower()
    raw_tokens = re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", lowered)
    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in STOPWORDS and len(tok) <= 4:
            continue
        tokens.append(tok)
        # Also index sub-parts and stripped form for hyphenated codes (err-402 -> err, 402, err402)
        if "-" in tok or "_" in tok:
            parts = [p for p in re.split(r"[-_]", tok) if p]
            tokens.extend(parts)
            tokens.append("".join(parts))
        # Lightweight stem normalization so charged/charges/charging and refunds/refunded match
        elif len(tok) > 5 and tok.endswith("ing"):
            tokens.append(tok[:-3])
        elif len(tok) > 4 and tok.endswith("ed"):
            tokens.append(tok[:-2])
            tokens.append(tok[:-1])
        elif len(tok) > 4 and tok.endswith("es"):
            tokens.append(tok[:-2])
            tokens.append(tok[:-1])
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tokens.append(tok[:-1])
    return tokens


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    doc_title: str
    category: str
    file_type: str
    version: int
    section_title: str | None
    parent_heading: str | None
    clause_id: str | None
    page_number: int | None
    content: str
    vector_score: float
    bm25_score: float
    hybrid_score: float
    rerank_score: float


@dataclass
class ConflictNotice:
    document_a_id: uuid.UUID
    document_a_title: str
    document_b_id: uuid.UUID
    document_b_title: str
    reason: str


@dataclass
class PreloadedQAMatch:
    id: uuid.UUID
    question: str
    answer: str
    category: str
    source: str
    vector_score: float
    bm25_score: float
    rerank_score: float


@dataclass
class RAGQueryResult:
    query: str
    supported: bool
    answer_suppressed: bool
    confidence: float
    confidence_threshold: float
    answer: str | None
    suppression_reason: str | None
    embedding_provider: str
    knowledge_gap_logged: bool
    knowledge_gap_id: uuid.UUID | None
    conflict_detected: bool
    conflicts: list[ConflictNotice] = field(default_factory=list)
    citations: list[RetrievedChunk] = field(default_factory=list)
    best_candidates: list[RetrievedChunk] = field(default_factory=list)
    preloaded_matches: list[PreloadedQAMatch] = field(default_factory=list)
    best_preloaded_score: float = 0.0
    match_tier: str = "unique_question"
    answer_source: str | None = None


def _compute_bm25_scores(
    query: str,
    corpus_tokens: list[list[str]],
    precomputed_bm25: BM25Okapi | None = None,
    precomputed_idf: dict[str, float] | None = None,
) -> list[float]:
    if not corpus_tokens:
        return []
    query_tokens = tokenize_for_bm25(query)
    if not query_tokens:
        return [0.0] * len(corpus_tokens)

    n_docs = len(corpus_tokens)
    if precomputed_bm25 is not None:
        bm25 = precomputed_bm25
    else:
        bm25 = BM25Okapi(corpus_tokens)
        term_df: dict[str, int] = {}
        for doc_tokens in corpus_tokens:
            for tok in set(doc_tokens):
                term_df[tok] = term_df.get(tok, 0) + 1

        idf_floor = 0.65 if n_docs <= 3 else 0.20
        for term, idf_val in list(bm25.idf.items()):
            if idf_val <= idf_floor:
                df = term_df.get(term, 1)
                bm25.idf[term] = max(idf_floor, math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5)))

    raw_scores = [float(s) for s in bm25.get_scores(query_tokens)]
    max_s = max(raw_scores) if raw_scores else 0.0
    if max_s <= 1e-9:
        return [0.0] * len(corpus_tokens)

    # Blend relative rank normalization with saturated absolute magnitude so single weak match stays low
    saturation = 1.2 if n_docs <= 3 else 2.0
    return [
        min(1.0, (s / max_s) * min(1.0, s / saturation))
        for s in raw_scores
    ]


def _get_or_build_corpus_cache(db: Session) -> tuple[str, list[dict[str, Any]], BM25Okapi | None]:
    """Fetch active indexed chunks and reuse cached BM25 index until KB state changes."""
    db_key = f"{db.bind.url}:{id(db.bind)}" if db.bind is not None else "default"
    sig_row = db.execute(
        select(func.count(KBChunk.id), func.max(KnowledgeDocument.updated_at))
        .select_from(KBChunk)
        .join(KnowledgeDocument, KBChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.is_active.is_(True),
            KnowledgeDocument.status == "indexed",
        )
    ).one()
    chunk_count = int(sig_row[0] or 0)
    max_updated = sig_row[1].isoformat() if sig_row[1] else "none"
    sig = f"{db_key}:{_CACHE_EPOCH}:{chunk_count}:{max_updated}"

    with _CACHE_LOCK:
        cached = _CORPUS_CACHE.get(db_key)
        if cached is not None and cached["sig"] == sig:
            return sig, cached["items"], cached["bm25"]

    rows = db.execute(
        select(KBChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KBChunk.document_id == KnowledgeDocument.id)
        .where(
            KnowledgeDocument.is_active.is_(True),
            KnowledgeDocument.status == "indexed",
        )
    ).all()

    items: list[dict[str, Any]] = []
    corpus_tokens: list[list[str]] = []
    for chunk, doc in rows:
        tokens = tokenize_for_bm25(chunk.content)
        corpus_tokens.append(tokens)
        items.append(
            {
                "chunk_id": chunk.id,
                "document_id": doc.id,
                "doc_title": doc.doc_title,
                "category": doc.category,
                "file_type": doc.file_type,
                "version": doc.version,
                "section_title": chunk.section_title,
                "parent_heading": chunk.parent_heading,
                "clause_id": chunk.clause_id,
                "page_number": chunk.page_number,
                "content": chunk.content,
                "embedding": chunk.embedding if isinstance(chunk.embedding, list) else [],
                "tokens": tokens,
            }
        )

    bm25_index: BM25Okapi | None = None
    if corpus_tokens:
        bm25_index = BM25Okapi(corpus_tokens)
        n_docs = len(corpus_tokens)
        term_df: dict[str, int] = {}
        for doc_tokens in corpus_tokens:
            for tok in set(doc_tokens):
                term_df[tok] = term_df.get(tok, 0) + 1
        idf_floor = 0.65 if n_docs <= 3 else 0.20
        for term, idf_val in list(bm25_index.idf.items()):
            if idf_val <= idf_floor:
                df = term_df.get(term, 1)
                bm25_index.idf[term] = max(
                    idf_floor, math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                )

    with _CACHE_LOCK:
        _CORPUS_CACHE[db_key] = {"sig": sig, "items": items, "bm25": bm25_index}
    return sig, items, bm25_index


def _get_or_build_qa_cache(db: Session) -> tuple[str, list[dict[str, Any]], BM25Okapi | None]:
    """Fetch approved active PreloadedQA rows and reuse cached BM25 index until mutated."""
    db_key = f"{db.bind.url}:{id(db.bind)}" if db.bind is not None else "default"
    sig_row = db.execute(
        select(func.count(PreloadedQA.id), func.max(PreloadedQA.updated_at)).where(
            PreloadedQA.is_active.is_(True),
            PreloadedQA.is_approved.is_(True),
        )
    ).one()
    qa_count = int(sig_row[0] or 0)
    max_updated = sig_row[1].isoformat() if sig_row[1] else "none"
    sig = f"{db_key}:{_CACHE_EPOCH}:qa:{qa_count}:{max_updated}"

    with _CACHE_LOCK:
        cached = _QA_CACHE.get(db_key)
        if cached is not None and cached["sig"] == sig:
            return sig, cached["items"], cached["bm25"]

    rows = db.scalars(
        select(PreloadedQA).where(
            PreloadedQA.is_active.is_(True),
            PreloadedQA.is_approved.is_(True),
        )
    ).all()

    items: list[dict[str, Any]] = []
    corpus_tokens: list[list[str]] = []
    for qa in rows:
        searchable = f"{qa.question} {' '.join(qa.keywords or [])} {qa.answer}"
        tokens = tokenize_for_bm25(searchable)
        corpus_tokens.append(tokens)
        items.append(
            {
                "id": qa.id,
                "question": qa.question,
                "answer": qa.answer,
                "category": qa.category,
                "source": qa.source,
                "searchable": searchable,
                "embedding": qa.embedding if isinstance(qa.embedding, list) else [],
                "tokens": tokens,
            }
        )

    bm25_index: BM25Okapi | None = None
    if corpus_tokens:
        bm25_index = BM25Okapi(corpus_tokens)
        n_docs = len(corpus_tokens)
        term_df: dict[str, int] = {}
        for doc_tokens in corpus_tokens:
            for tok in set(doc_tokens):
                term_df[tok] = term_df.get(tok, 0) + 1
        idf_floor = 0.65 if n_docs <= 3 else 0.20
        for term, idf_val in list(bm25_index.idf.items()):
            if idf_val <= idf_floor:
                df = term_df.get(term, 1)
                bm25_index.idf[term] = max(
                    idf_floor, math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                )

    with _CACHE_LOCK:
        _QA_CACHE[db_key] = {"sig": sig, "items": items, "bm25": bm25_index}

    return sig, items, bm25_index


def _query_preloaded_qa(
    db: Session,
    cleaned_query: str,
    query_vector: list[float],
    top_k: int = 3,
) -> tuple[str, list[PreloadedQAMatch]]:
    """Run Vector + BM25 + RRF hybrid search across approved pre-stored Q&A pairs."""
    qa_sig, qa_items, qa_bm25 = _get_or_build_qa_cache(db)
    if not qa_items:
        return qa_sig, []

    vector_scores = [
        _cosine_similarity(query_vector, item["embedding"]) for item in qa_items
    ]
    bm25_scores = _compute_bm25_scores(
        cleaned_query,
        [item["tokens"] for item in qa_items],
        precomputed_bm25=qa_bm25,
    )

    v_ranked = sorted(range(len(qa_items)), key=lambda i: vector_scores[i], reverse=True)
    b_ranked = sorted(range(len(qa_items)), key=lambda i: bm25_scores[i], reverse=True)
    v_rank = {idx: rank + 1 for rank, idx in enumerate(v_ranked)}
    b_rank = {idx: rank + 1 for rank, idx in enumerate(b_ranked)}

    matches: list[PreloadedQAMatch] = []
    for idx, item in enumerate(qa_items):
        v_score = vector_scores[idx]
        b_score = bm25_scores[idx]
        rrf_raw = (1.0 / (60.0 + v_rank[idx])) + (1.0 / (60.0 + b_rank[idx]))
        rrf_norm = min(1.0, rrf_raw / (2.0 / 61.0))
        hybrid = 0.42 * v_score + 0.43 * b_score + 0.15 * rrf_norm
        rerank = _rerank_score(
            query=cleaned_query,
            chunk_content=item["searchable"],
            section_title=item["question"],
            clause_id=None,
            vector_score=v_score,
            bm25_score=b_score,
            hybrid_score=hybrid,
        )
        matches.append(
            PreloadedQAMatch(
                id=item["id"],
                question=item["question"],
                answer=item["answer"],
                category=item["category"],
                source=item["source"],
                vector_score=round(v_score, 4),
                bm25_score=round(b_score, 4),
                rerank_score=rerank,
            )
        )

    matches.sort(key=lambda m: m.rerank_score, reverse=True)
    return qa_sig, matches[: max(1, top_k)]


def _resolve_match_tier(
    best_preloaded_score: float,
    best_kb_score: float,
) -> str:
    settings = get_settings()
    if best_preloaded_score >= settings.HYBRID_RAG_PRELOADED_THRESHOLD:
        return "preloaded_qa"
    if max(best_preloaded_score, best_kb_score) >= settings.HYBRID_RAG_PARTIAL_THRESHOLD:
        return "hybrid_kb"
    return "unique_question"


def _rerank_score(
    query: str,
    chunk_content: str,
    section_title: str | None,
    clause_id: str | None,
    vector_score: float,
    bm25_score: float,
    hybrid_score: float,
) -> float:
    """Calibrated reranker combining hybrid score, phrase overlap, heading match, and error-code exactness."""
    q_lower = query.lower().strip()
    c_lower = chunk_content.lower()
    sec_lower = (section_title or "").lower()
    clause_lower = (clause_id or "").lower()

    q_terms = set(tokenize_for_bm25(query))
    c_terms = set(tokenize_for_bm25(chunk_content))
    term_coverage = (len(q_terms & c_terms) / len(q_terms)) if q_terms else 0.0

    # Exact error code match check (e.g. ERR-402)
    q_codes = {m.group(0).lower() for m in ERROR_CODE_RE.finditer(query)}
    code_bonus = 0.0
    if q_codes:
        matched_codes = sum(
            1 for code in q_codes if code in c_lower or code in clause_lower
        )
        if matched_codes > 0:
            code_bonus = 0.25 * (matched_codes / len(q_codes))
        else:
            # Query explicitly asked for an error code not present in this chunk
            code_bonus = -0.15

    # Exact phrase or multi-word sequence bonus
    phrase_bonus = 0.0
    if len(q_lower) >= 6 and q_lower in c_lower:
        phrase_bonus = 0.18

    heading_overlap = (
        len(q_terms & set(tokenize_for_bm25(sec_lower))) / len(q_terms)
        if (q_terms and sec_lower)
        else 0.0
    )

    score = (
        0.50 * hybrid_score
        + 0.28 * term_coverage
        + 0.12 * max(vector_score, bm25_score)
        + 0.10 * heading_overlap
        + code_bonus
        + phrase_bonus
    )
    return max(0.0, min(1.0, round(score, 4)))


def _detect_conflicts(chunks: list[RetrievedChunk]) -> list[ConflictNotice]:
    """Identify potential policy conflicts across distinct active documents."""
    if len(chunks) < 2:
        return []

    conflicts: list[ConflictNotice] = []
    seen_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()

    for i in range(len(chunks)):
        for j in range(i + 1, len(chunks)):
            a, b = chunks[i], chunks[j]
            if a.document_id == b.document_id:
                continue
            pair = (min(a.document_id, b.document_id), max(a.document_id, b.document_id))
            if pair in seen_pairs:
                continue

            # Compare numeric policy limits (e.g., 14 days vs 30 days) or negation polarity on overlapping terms
            terms_a = set(tokenize_for_bm25(a.content))
            terms_b = set(tokenize_for_bm25(b.content))
            overlap = len(terms_a & terms_b) / max(1, min(len(terms_a), len(terms_b)))
            if overlap < 0.25:
                continue

            nums_a = {m.group(0).lower().strip() for m in NUMBER_UNIT_RE.finditer(a.content)}
            nums_b = {m.group(0).lower().strip() for m in NUMBER_UNIT_RE.finditer(b.content)}
            if nums_a and nums_b and nums_a != nums_b:
                seen_pairs.add(pair)
                conflicts.append(
                    ConflictNotice(
                        document_a_id=a.document_id,
                        document_a_title=a.doc_title,
                        document_b_id=b.document_id,
                        document_b_title=b.doc_title,
                        reason=(
                            f"Differing quantitative policy limits found: "
                            f"{sorted(nums_a)} in '{a.doc_title}' vs {sorted(nums_b)} in '{b.doc_title}'."
                        ),
                    )
                )
                continue

            neg_a = bool(re.search(r"\b(not allowed|prohibited|never|no refunds|ineligible)\b", a.content, re.I))
            neg_b = bool(re.search(r"\b(not allowed|prohibited|never|no refunds|ineligible)\b", b.content, re.I))
            if neg_a != neg_b:
                seen_pairs.add(pair)
                conflicts.append(
                    ConflictNotice(
                        document_a_id=a.document_id,
                        document_a_title=a.doc_title,
                        document_b_id=b.document_id,
                        document_b_title=b.doc_title,
                        reason=(
                            f"Conflicting eligibility or prohibition statements between "
                            f"'{a.doc_title}' and '{b.doc_title}'."
                        ),
                    )
                )

    return conflicts


def _log_knowledge_gap(
    db: Session,
    query: str,
    confidence: float,
    conversation_id: uuid.UUID | None = None,
) -> uuid.UUID:
    normalized_topic = query.strip()[:255]
    existing = db.scalar(
        select(KnowledgeGap).where(
            KnowledgeGap.topic == normalized_topic,
            KnowledgeGap.status == "open",
        )
    )
    if existing is not None:
        total = existing.occurrence_count + 1
        existing.avg_retrieval_confidence = round(
            ((existing.avg_retrieval_confidence * existing.occurrence_count) + confidence) / total,
            4,
        )
        existing.occurrence_count = total
        db.commit()
        db.refresh(existing)
        return existing.id

    gap = KnowledgeGap(
        topic=normalized_topic,
        sample_query=query.strip(),
        occurrence_count=1,
        avg_retrieval_confidence=round(confidence, 4),
        status="open",
        conversation_id=conversation_id,
    )
    db.add(gap)
    db.commit()
    db.refresh(gap)
    return gap.id


def _build_grounded_answer(citations: list[RetrievedChunk], conflicts: list[ConflictNotice]) -> str:
    lead = citations[0]
    ref_parts = [lead.doc_title]
    if lead.section_title:
        ref_parts.append(f"Section: {lead.section_title}")
    if lead.page_number is not None:
        ref_parts.append(f"Page {lead.page_number}")
    if lead.clause_id:
        ref_parts.append(f"Clause {lead.clause_id}")

    excerpt = lead.content.strip()
    if len(excerpt) > 500:
        excerpt = excerpt[:497].rstrip() + "..."

    answer = f"Based on {' · '.join(ref_parts)}:\n{excerpt}"
    if conflicts:
        answer += f"\n\nPolicy Conflict Notice: {conflicts[0].reason}"
    return answer


def query_knowledge_base(
    db: Session,
    query: str,
    top_k: int = 5,
    confidence_threshold: float = 0.36,
    log_gaps: bool = True,
    conversation_id: uuid.UUID | None = None,
) -> RAGQueryResult:
    """Execute hybrid retrieval (Vector + BM25 + RRF + Rerank) with cached corpus index."""
    cleaned_query = query.strip()
    corpus_sig, items, cached_bm25 = _get_or_build_corpus_cache(db)
    qa_sig, _, _ = _get_or_build_qa_cache(db)

    cache_key = (
        corpus_sig,
        qa_sig,
        cleaned_query.lower(),
        max(1, top_k),
        round(confidence_threshold, 4),
    )
    if not log_gaps:
        with _CACHE_LOCK:
            hit = _QUERY_CACHE.get(cache_key)
            if hit is not None and (time.monotonic() - hit[0]) <= _QUERY_CACHE_TTL_SEC:
                return hit[1]

    embedder = get_embedding_service()
    query_batch = embedder.embed_texts([cleaned_query])
    query_vector = query_batch.vectors[0]
    _, preloaded_matches = _query_preloaded_qa(db, cleaned_query, query_vector, top_k=3)
    best_preloaded_score = (
        preloaded_matches[0].rerank_score if preloaded_matches else 0.0
    )

    if not items:
        match_tier = _resolve_match_tier(best_preloaded_score, 0.0)
        if preloaded_matches and best_preloaded_score >= confidence_threshold:
            return RAGQueryResult(
                query=cleaned_query,
                supported=True,
                answer_suppressed=False,
                confidence=round(best_preloaded_score, 4),
                confidence_threshold=confidence_threshold,
                answer=preloaded_matches[0].answer,
                suppression_reason=None,
                embedding_provider=query_batch.provider_mode,
                knowledge_gap_logged=False,
                knowledge_gap_id=None,
                conflict_detected=False,
                conflicts=[],
                citations=[],
                best_candidates=[],
                preloaded_matches=preloaded_matches,
                best_preloaded_score=round(best_preloaded_score, 4),
                match_tier=match_tier,
                answer_source="preloaded_qa",
            )
        gap_id = (
            _log_knowledge_gap(db, cleaned_query, best_preloaded_score, conversation_id)
            if log_gaps
            else None
        )
        return RAGQueryResult(
            query=cleaned_query,
            supported=False,
            answer_suppressed=True,
            confidence=round(best_preloaded_score, 4),
            confidence_threshold=confidence_threshold,
            answer=None,
            suppression_reason="No indexed policy documents are available in the knowledge base.",
            embedding_provider=query_batch.provider_mode,
            knowledge_gap_logged=gap_id is not None,
            knowledge_gap_id=gap_id,
            conflict_detected=False,
            conflicts=[],
            citations=[],
            best_candidates=[],
            preloaded_matches=preloaded_matches,
            best_preloaded_score=round(best_preloaded_score, 4),
            match_tier=match_tier,
        )

    # Vector scores (pgvector SQL distance when on PostgreSQL, cosine fallback on SQLite)
    vector_scores_by_id: dict[uuid.UUID, float] = {}
    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect_name == "postgresql":
        try:
            pg_rows = db.execute(
                text(
                    """
                    SELECT c.id, 1.0 - (c.embedding <=> :qvec) AS sim
                    FROM kb_chunks c
                    JOIN knowledge_documents d ON d.id = c.document_id
                    WHERE d.is_active = true AND d.status = 'indexed' AND c.embedding IS NOT NULL
                    """
                ),
                {"qvec": str(query_vector)},
            ).all()
            for cid, sim in pg_rows:
                vector_scores_by_id[uuid.UUID(str(cid))] = max(0.0, min(1.0, float(sim or 0.0)))
        except Exception:
            vector_scores_by_id = {}

    if not vector_scores_by_id:
        for item in items:
            vector_scores_by_id[item["chunk_id"]] = _cosine_similarity(
                query_vector, item["embedding"]
            )

    # BM25 scores (reusing cached corpus index & tokens)
    corpus_tokens = [item["tokens"] for item in items]
    bm25_scores = _compute_bm25_scores(
        cleaned_query, corpus_tokens, precomputed_bm25=cached_bm25
    )

    # Rank lists for RRF
    vector_ranked_ids = [
        item["chunk_id"]
        for item in sorted(
            items,
            key=lambda it: vector_scores_by_id.get(it["chunk_id"], 0.0),
            reverse=True,
        )
    ]
    bm25_ranked_indices = sorted(
        range(len(items)), key=lambda idx: bm25_scores[idx], reverse=True
    )
    vector_rank = {cid: rank + 1 for rank, cid in enumerate(vector_ranked_ids)}
    bm25_rank = {items[idx]["chunk_id"]: rank + 1 for rank, idx in enumerate(bm25_ranked_indices)}

    candidates: list[RetrievedChunk] = []
    for idx, item in enumerate(items):
        cid = item["chunk_id"]
        v_score = vector_scores_by_id.get(cid, 0.0)
        b_score = bm25_scores[idx]

        # RRF normalized to [0, 1] relative to theoretical max (2 / 61)
        rrf_raw = (1.0 / (60.0 + vector_rank[cid])) + (
            1.0 / (60.0 + bm25_rank[cid])
        )
        rrf_norm = min(1.0, rrf_raw / (2.0 / 61.0))

        # Hybrid score blends semantic cosine, BM25 lexical, and RRF consensus
        hybrid = 0.42 * v_score + 0.43 * b_score + 0.15 * rrf_norm
        rerank = _rerank_score(
            query=cleaned_query,
            chunk_content=item["content"],
            section_title=item["section_title"],
            clause_id=item["clause_id"],
            vector_score=v_score,
            bm25_score=b_score,
            hybrid_score=hybrid,
        )
        candidates.append(
            RetrievedChunk(
                chunk_id=cid,
                document_id=item["document_id"],
                doc_title=item["doc_title"],
                category=item["category"],
                file_type=item["file_type"],
                version=item["version"],
                section_title=item["section_title"],
                parent_heading=item["parent_heading"],
                clause_id=item["clause_id"],
                page_number=item["page_number"],
                content=item["content"],
                vector_score=round(v_score, 4),
                bm25_score=round(b_score, 4),
                hybrid_score=round(hybrid, 4),
                rerank_score=rerank,
            )
        )

    candidates.sort(key=lambda c: c.rerank_score, reverse=True)
    top_candidates = candidates[: max(1, top_k)]
    top_confidence = top_candidates[0].rerank_score if top_candidates else 0.0

    # Verify explicit code presence if query specifically requests an error code
    q_codes = {m.group(0).lower() for m in ERROR_CODE_RE.finditer(cleaned_query)}
    if q_codes and top_candidates:
        has_exact_code = any(
            code in top_candidates[0].content.lower()
            or code in (top_candidates[0].clause_id or "").lower()
            for code in q_codes
        )
        if not has_exact_code:
            top_confidence = min(top_confidence, confidence_threshold - 0.05)

    match_tier = _resolve_match_tier(best_preloaded_score, top_confidence)
    best_candidates = top_candidates[:3]

    if top_confidence < confidence_threshold:
        if preloaded_matches and best_preloaded_score >= confidence_threshold:
            res = RAGQueryResult(
                query=cleaned_query,
                supported=True,
                answer_suppressed=False,
                confidence=round(best_preloaded_score, 4),
                confidence_threshold=confidence_threshold,
                answer=preloaded_matches[0].answer,
                suppression_reason=None,
                embedding_provider=query_batch.provider_mode,
                knowledge_gap_logged=False,
                knowledge_gap_id=None,
                conflict_detected=False,
                conflicts=[],
                citations=[],
                best_candidates=best_candidates,
                preloaded_matches=preloaded_matches,
                best_preloaded_score=round(best_preloaded_score, 4),
                match_tier=match_tier,
                answer_source="preloaded_qa",
            )
            if not log_gaps:
                with _CACHE_LOCK:
                    _QUERY_CACHE[cache_key] = (time.monotonic(), res)
            return res

        gap_id = (
            _log_knowledge_gap(db, cleaned_query, top_confidence, conversation_id)
            if log_gaps
            else None
        )
        res = RAGQueryResult(
            query=cleaned_query,
            supported=False,
            answer_suppressed=True,
            confidence=round(max(top_confidence, best_preloaded_score), 4),
            confidence_threshold=confidence_threshold,
            answer=None,
            suppression_reason=(
                f"Retrieval confidence ({top_confidence:.2f}) is below threshold "
                f"({confidence_threshold:.2f}). Answer suppressed to prevent unsupported claims."
            ),
            embedding_provider=query_batch.provider_mode,
            knowledge_gap_logged=gap_id is not None,
            knowledge_gap_id=gap_id,
            conflict_detected=False,
            conflicts=[],
            citations=[],
            best_candidates=best_candidates,
            preloaded_matches=preloaded_matches,
            best_preloaded_score=round(best_preloaded_score, 4),
            match_tier=match_tier,
        )
        if not log_gaps:
            with _CACHE_LOCK:
                _QUERY_CACHE[cache_key] = (time.monotonic(), res)
        return res

    relevant_citations = [
        c for c in top_candidates if c.rerank_score >= max(0.22, confidence_threshold * 0.6)
    ] or top_candidates[:1]

    conflicts = _detect_conflicts(relevant_citations)
    grounded_answer = _build_grounded_answer(relevant_citations, conflicts)

    res = RAGQueryResult(
        query=cleaned_query,
        supported=True,
        answer_suppressed=False,
        confidence=round(max(top_confidence, best_preloaded_score), 4),
        confidence_threshold=confidence_threshold,
        answer=grounded_answer,
        suppression_reason=None,
        embedding_provider=query_batch.provider_mode,
        knowledge_gap_logged=False,
        knowledge_gap_id=None,
        conflict_detected=len(conflicts) > 0,
        conflicts=conflicts,
        citations=relevant_citations,
        best_candidates=best_candidates,
        preloaded_matches=preloaded_matches,
        best_preloaded_score=round(best_preloaded_score, 4),
        match_tier=match_tier,
        answer_source="hybrid_kb",
    )
    with _CACHE_LOCK:
        _QUERY_CACHE[cache_key] = (time.monotonic(), res)
    return res
