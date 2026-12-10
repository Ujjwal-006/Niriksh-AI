from dataclasses import dataclass
import json
import logging
from collections.abc import Sequence
from typing import Any
import uuid

import httpx

from app.core.config import get_settings
from app.services.rag.retrieval import PreloadedQAMatch, RAGQueryResult, RetrievedChunk

logger = logging.getLogger(__name__)


@dataclass
class SuggestionOption:
    id: str
    title: str
    reply_text: str
    tone: str
    source_doc_title: str
    source_reference: str


@dataclass
class GroundedSuggestionsResult:
    suggestions: list[SuggestionOption]
    provider_mode: str
    suppressed: bool
    suppression_reason: str | None = None


def _format_ref(cit: RetrievedChunk) -> str:
    parts = [f"{cit.doc_title} (v{cit.version})"]
    if cit.section_title:
        parts.append(f"Section: {cit.section_title}")
    if cit.page_number is not None:
        parts.append(f"Page {cit.page_number}")
    if cit.clause_id:
        parts.append(f"Clause {cit.clause_id}")
    return " · ".join(parts)


def _clean_excerpt(snippet: str, max_len: int = 240) -> str:
    lines = [
        ln.strip()
        for ln in snippet.splitlines()
        if ln.strip() and not ln.strip().startswith("[")
    ]
    body = " ".join(lines) if lines else snippet.strip()
    if len(body) > max_len:
        return body[: max_len - 3].rstrip() + "..."
    return body


def _fallback_grounded_suggestions(
    rag_result: RAGQueryResult,
    sentiment: str,
) -> list[SuggestionOption]:
    """Generate 1-2 strictly grounded reply drafts directly from retrieved citations."""
    citations = rag_result.citations
    if not citations:
        return []

    lead = citations[0]
    lead_excerpt = _clean_excerpt(lead.content)
    lead_ref = _format_ref(lead)

    empathy_prefix = (
        "I completely understand your frustration and want to get this sorted out for you right away. "
        if sentiment in ("angry", "frustrated", "concerned")
        else "Thank you for reaching out with these details. "
    )

    option_1 = SuggestionOption(
        id="sug-policy-direct",
        title="Direct Policy Resolution",
        reply_text=(
            f"{empathy_prefix}Per our {lead.doc_title}: {lead_excerpt} "
            f"Could you please confirm your account email or invoice reference so I can proceed?"
        ),
        tone="empathetic_direct",
        source_doc_title=lead.doc_title,
        source_reference=lead_ref,
    )

    options = [option_1]
    if len(citations) >= 2:
        second = citations[1]
        second_excerpt = _clean_excerpt(second.content, max_len=200)
        options.append(
            SuggestionOption(
                id="sug-secondary-context",
                title="Comprehensive Policy + Verification",
                reply_text=(
                    f"Thanks for flagging this. To confirm our guidelines under {lead.doc_title} "
                    f"and {second.doc_title}: {lead_excerpt} Additionally: {second_excerpt} "
                    f"Please share your reference ID so we can verify and complete the next step."
                ),
                tone="thorough",
                source_doc_title=second.doc_title,
                source_reference=_format_ref(second),
            )
        )
    else:
        options.append(
            SuggestionOption(
                id="sug-verify-first",
                title="Verification-First Follow-up",
                reply_text=(
                    f"{empathy_prefix}Before I apply the policy ({lead_ref}), "
                    f"please verify your account ID or last 4 digits of the invoice. "
                    f"For reference: {lead_excerpt}"
                ),
                tone="verification_first",
                source_doc_title=lead.doc_title,
                source_reference=lead_ref,
            )
        )

    return options


def _try_openai_grounded_suggestions(
    api_key: str,
    customer_message: str,
    rag_result: RAGQueryResult,
) -> list[SuggestionOption] | None:
    citations_block = "\n".join(
        f"[{idx+1}] {_format_ref(c)}: {c.content}"
        for idx, c in enumerate(rag_result.citations[:3])
    )
    prompt = (
        "You are an AI support copilot. Generate strictly 2 concise agent reply suggestions "
        "using ONLY facts from the provided policy excerpts. Never invent numbers, timelines, or rules.\n"
        f"Customer message (redacted): {customer_message}\n\n"
        f"Policy excerpts:\n{citations_block}\n\n"
        'Return JSON: {"suggestions":[{"title":"...","reply_text":"...","tone":"..."}]}'
    )
    try:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "gpt-4o-mini",
                "response_format": {"type": "json_object"},
                "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=8.0,
        )
        if resp.status_code != 200:
            return None
        parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
        raw_list = parsed.get("suggestions", [])[:2]
        if not raw_list:
            return None
        lead = rag_result.citations[0]
        return [
            SuggestionOption(
                id=f"sug-llm-{i+1}",
                title=str(item.get("title") or f"Suggested Reply {i+1}"),
                reply_text=str(item["reply_text"]),
                tone=str(item.get("tone") or "grounded"),
                source_doc_title=lead.doc_title,
                source_reference=_format_ref(lead),
            )
            for i, item in enumerate(raw_list)
            if item.get("reply_text")
        ]
    except Exception as exc:  # noqa: BLE001
        logger.warning("OpenAI suggestion generation failed; falling back cleanly: %s", exc)
        return None


def _try_gemini_grounded_suggestions(
    api_key: str,
    model: str,
    customer_message: str,
    rag_result: RAGQueryResult,
) -> list[SuggestionOption] | None:
    citations_block = "\n".join(
        f"[{idx+1}] {_format_ref(c)}: {c.content}"
        for idx, c in enumerate(rag_result.citations[:3])
    )
    has_kb = bool(rag_result.supported and rag_result.citations)
    prompt = (
        "You are an AI support copilot for Niriksh AI. Generate strictly 2 concise agent reply suggestions "
        "(each UNDER 60 words), polite and Hinglish/multilingual-friendly matching the customer's language. "
        + (
            "Use ONLY facts from the policy excerpts below. Never invent numbers, timelines, or account data.\n"
            if has_kb
            else "No KB policy matched. Give safe general guidance only without inventing account figures or SLAs.\n"
        )
        + f"Customer message (redacted): {customer_message}\n\n"
        + (f"Policy excerpts:\n{citations_block}\n\n" if has_kb else "")
        + 'Return pure JSON: {"suggestions":[{"title":"...","reply_text":"...","tone":"..."}]}'
    )
    try:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        resp = httpx.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json",
                },
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        raw_text = (
            resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        )
        parsed = json.loads(raw_text)
        raw_list = parsed.get("suggestions", [])[:2]
        if not raw_list:
            return None
        doc_title = (
            rag_result.citations[0].doc_title if has_kb else "General Guidance Fallback"
        )
        doc_ref = (
            _format_ref(rag_result.citations[0])
            if has_kb
            else "General Q&A Fallback (No KB Match)"
        )
        return [
            SuggestionOption(
                id=f"sug-gemini-{i+1}",
                title=str(item.get("title") or f"Gemini Reply {i+1}"),
                reply_text=str(item["reply_text"]),
                tone=str(item.get("tone") or "grounded_concise"),
                source_doc_title=doc_title,
                source_reference=doc_ref,
            )
            for i, item in enumerate(raw_list)
            if item.get("reply_text")
        ]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gemini suggestion generation failed; falling back cleanly: %s", exc)
        return None


PRELOADED_GROUNDED_SYSTEM_PROMPT = """
You are Niriksh AI's Hybrid RAG Customer Support Agent.
A relevant Pre-Loaded Answer and/or Knowledge Base policy excerpt matched the customer's question.

Strict Rules:
1. Primary Source of Truth: Base your reply strictly on the Pre-Loaded Answer and Knowledge Base Policy Excerpts below. Never invent numbers, refund windows, fees, SLAs, or account statuses not present in the provided data.
2. Personalize & Adapt: Rewrite the pre-stored answer naturally for the customer's exact wording, sentiment (angry/frustrated -> calm, empathetic, reassuring; neutral/positive -> warm, concise), and language (English, Hindi, or Hinglish).
3. Privacy: Input text may contain [REDACTED_*] tokens. Never ask the customer to repeat full card numbers, passwords, or SSNs.
4. Output Format: Plain conversational text only (no markdown headings, no JSON, no "[1]" citation tags, no "As an AI" disclaimers). Keep it clear and concise (2-4 sentences, under 85 words).
""".strip()

UNIQUE_QUESTION_SYSTEM_PROMPT = """
You are Niriksh AI's Live Customer Support Specialist answering a unique customer question that has no exact match in our pre-stored Knowledge Base.

Strict Rules:
1. Helpful & Safe Guidance: Give a clear, polite, practical answer directly addressing the customer's question.
2. No Hallucinated Company Rules: Do NOT invent company-specific refund amounts, discount percentages, SLA credits, internal dates, or account balances. If account-specific action is required, state what non-sensitive detail (e.g., order/invoice ID or registered email) is needed and offer specialist follow-up.
3. Tone & Language Mirroring: Match the customer's sentiment and reply in the same language/script style (English, Hindi, or Hinglish).
4. Privacy: Input text may contain [REDACTED_*] tokens. Never ask for full card numbers, passwords, or SSNs.
5. Output Format: Plain conversational text only (no markdown headings, no JSON, no "As an AI" disclaimers). Keep it concise (2-4 sentences, under 85 words).
""".strip()


@dataclass
class HybridAnswerResult:
    text: str | None
    provider: str
    match_tier: str
    used_preloaded_qa_id: uuid.UUID | None = None
    is_unique_generated: bool = False
    fallback_reason: str | None = None


def _call_gemini_prompt(
    system_prompt: str,
    user_prompt: str,
    max_output_tokens: int = 240,
) -> tuple[str | None, str | None]:
    """Invoke Gemini generateContent and return (text, error_reason)."""
    settings = get_settings()
    api_key = settings.GEMINI_API_KEY.strip()
    if settings.LLM_PROVIDER not in ("auto", "gemini"):
        return None, f"LLM_PROVIDER={settings.LLM_PROVIDER}"
    if not api_key:
        return None, "GEMINI_API_KEY missing"

    try:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.GEMINI_MODEL}:generateContent?key={api_key}"
        )
        resp = httpx.post(
            url,
            json={
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": max_output_tokens,
                },
            },
            timeout=10.0,
        )
        if resp.status_code != 200:
            logger.warning("Gemini returned status %s: %s", resp.status_code, resp.text[:200])
            return None, f"Gemini HTTP {resp.status_code}"
        candidates = resp.json().get("candidates") or []
        if not candidates:
            return None, "Gemini returned no candidates"
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            return None, "Gemini returned empty text"
        return text, None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gemini call failed: %s", exc)
        return None, str(exc)


def generate_hybrid_rag_answer(
    query: str,
    rag_result: RAGQueryResult,
    customer_name: str = "Customer",
    customer_tier: str = "standard",
    intent: str | None = None,
    sentiment: str | None = None,
    recent_history: Sequence[tuple[str, str]] | None = None,
    allow_unique_gemini: bool = True,
    guaranteed_fallback: bool = True,
) -> HybridAnswerResult:
    """Resolve an answer via 3-tier Hybrid RAG (Pre-Stored Q&A -> Hybrid KB -> Gemini Unique + Guaranteed Fallback)."""
    match_tier = rag_result.match_tier or "unique_question"
    preloaded: list[PreloadedQAMatch] = list(rag_result.preloaded_matches or [])
    kb_chunks: list[RetrievedChunk] = list(
        rag_result.citations or rag_result.best_candidates or []
    )

    if not allow_unique_gemini and not rag_result.supported and match_tier == "unique_question":
        return HybridAnswerResult(
            text=None,
            provider="suppressed",
            match_tier=match_tier,
        )

    history_lines = [
        f"{'Customer' if sender == 'customer' else 'Agent'}: {text}"
        for sender, text in (recent_history or [])[-6:]
        if text and text.strip()
    ]
    history_block = "\n".join(history_lines) if history_lines else "No prior turns."

    relevant_preloaded = (
        [m for m in preloaded if m.rerank_score >= 0.18][:3]
        if match_tier in ("preloaded_qa", "hybrid_kb")
        else []
    )
    relevant_kb = (
        [c for c in kb_chunks if c.rerank_score >= 0.18][:4]
        if match_tier in ("preloaded_qa", "hybrid_kb")
        else []
    )

    preloaded_block = (
        "\n".join(
            f"[QA-{idx + 1}] (score={m.rerank_score:.2f}, category={m.category})\n"
            f"Q: {m.question}\nA: {m.answer}"
            for idx, m in enumerate(relevant_preloaded)
        )
        if relevant_preloaded
        else "None"
    )
    kb_block = (
        "\n".join(
            f"[{idx + 1}] {_format_ref(c)} (score={c.rerank_score:.2f}): {c.content}"
            for idx, c in enumerate(relevant_kb)
        )
        if relevant_kb
        else "None"
    )

    user_prompt = (
        f"Customer Metadata:\n"
        f"- Name: {customer_name} (Tier: {customer_tier})\n"
        f"- Detected Intent: {intent or 'general'}\n"
        f"- Sentiment: {sentiment or 'neutral'}\n\n"
        f"Recent Conversation History:\n{history_block}\n\n"
        f"Customer Question:\n{query}\n\n"
        f"Pre-Stored Q&A Matches:\n{preloaded_block}\n\n"
        f"Knowledge Base Policy Excerpts:\n{kb_block}\n\n"
        "Write the single best customer-facing answer right now:"
    )

    # Mode A: Pre-stored Q&A or Hybrid KB context found -> ground Gemini in pre-stored data
    if match_tier in ("preloaded_qa", "hybrid_kb"):
        gemini_text, err_reason = _call_gemini_prompt(
            PRELOADED_GROUNDED_SYSTEM_PROMPT, user_prompt
        )
        if gemini_text:
            return HybridAnswerResult(
                text=gemini_text,
                provider="gemini_preloaded" if match_tier == "preloaded_qa" else "gemini_hybrid_kb",
                match_tier=match_tier,
                used_preloaded_qa_id=preloaded[0].id if preloaded else None,
            )

        # Direct pre-stored fallback so an answer ALWAYS arrives even if Gemini is unavailable
        if preloaded and (
            match_tier == "preloaded_qa"
            or not kb_chunks
            or preloaded[0].rerank_score >= kb_chunks[0].rerank_score
        ):
            return HybridAnswerResult(
                text=preloaded[0].answer,
                provider="preloaded_direct_fallback",
                match_tier=match_tier,
                used_preloaded_qa_id=preloaded[0].id,
                fallback_reason=err_reason,
            )
        if kb_chunks:
            fallback_text = rag_result.answer or _clean_excerpt(kb_chunks[0].content, max_len=450)
            return HybridAnswerResult(
                text=fallback_text,
                provider="kb_direct_fallback",
                match_tier=match_tier,
                fallback_reason=err_reason,
            )

    # Mode B: Unique / unseen question -> let Gemini generate a fresh answer
    err_reason: str | None = None
    if allow_unique_gemini:
        gemini_text, err_reason = _call_gemini_prompt(
            UNIQUE_QUESTION_SYSTEM_PROMPT, user_prompt
        )
        if gemini_text:
            return HybridAnswerResult(
                text=gemini_text,
                provider="gemini_unique",
                match_tier="unique_question",
                is_unique_generated=True,
            )

    if not guaranteed_fallback:
        return HybridAnswerResult(
            text=None,
            provider="unavailable",
            match_tier=match_tier,
            fallback_reason=err_reason,
        )

    # Guaranteed fallback if Gemini failed on a unique question
    if preloaded and preloaded[0].rerank_score >= 0.15:
        return HybridAnswerResult(
            text=preloaded[0].answer,
            provider="preloaded_direct_fallback",
            match_tier=match_tier,
            used_preloaded_qa_id=preloaded[0].id,
            fallback_reason=err_reason,
        )
    if kb_chunks and kb_chunks[0].rerank_score >= 0.15:
        return HybridAnswerResult(
            text=_clean_excerpt(kb_chunks[0].content, max_len=420),
            provider="kb_direct_fallback",
            match_tier=match_tier,
            fallback_reason=err_reason,
        )
    return HybridAnswerResult(
        text=(
            "Thank you for reaching out! I have received your question and forwarded it "
            "to a support specialist, who is reviewing it and will follow up shortly."
        ),
        provider="holding_fallback",
        match_tier="unique_question",
        fallback_reason=err_reason,
    )


def generate_grounded_suggestions(
    customer_message_redacted: str,
    rag_result: RAGQueryResult,
    sentiment: str,
) -> GroundedSuggestionsResult:
    """Produce 1-2 policy-grounded suggestions or suppress when RAG confidence is insufficient."""
    settings = get_settings()

    if not rag_result.supported or rag_result.answer_suppressed or not rag_result.citations:
        if settings.LLM_PROVIDER in ("auto", "gemini") and settings.GEMINI_API_KEY.strip():
            gemini_fallback = _try_gemini_grounded_suggestions(
                settings.GEMINI_API_KEY.strip(),
                settings.GEMINI_MODEL,
                customer_message_redacted,
                rag_result,
            )
            if gemini_fallback:
                return GroundedSuggestionsResult(
                    suggestions=gemini_fallback,
                    provider_mode="gemini_general_qa_fallback",
                    suppressed=False,
                    suppression_reason="No matching KB policy found; general guidance fallback used.",
                )

        return GroundedSuggestionsResult(
            suggestions=[],
            provider_mode="suppressed_low_confidence",
            suppressed=True,
            suppression_reason=(
                rag_result.suppression_reason
                or "Insufficient policy retrieval confidence; suggestions suppressed."
            ),
        )

    if settings.LLM_PROVIDER in ("auto", "gemini") and settings.GEMINI_API_KEY.strip():
        gemini_sugs = _try_gemini_grounded_suggestions(
            settings.GEMINI_API_KEY.strip(),
            settings.GEMINI_MODEL,
            customer_message_redacted,
            rag_result,
        )
        if gemini_sugs:
            return GroundedSuggestionsResult(
                suggestions=gemini_sugs,
                provider_mode="gemini_grounded",
                suppressed=False,
            )

    if settings.LLM_PROVIDER in ("auto", "openai") and settings.OPENAI_API_KEY:
        llm_sugs = _try_openai_grounded_suggestions(
            settings.OPENAI_API_KEY,
            customer_message_redacted,
            rag_result,
        )
        if llm_sugs:
            return GroundedSuggestionsResult(
                suggestions=llm_sugs,
                provider_mode="openai_grounded",
                suppressed=False,
            )

    return GroundedSuggestionsResult(
        suggestions=_fallback_grounded_suggestions(rag_result, sentiment),
        provider_mode="grounded_template_fallback",
        suppressed=False,
    )
