import io
from fastapi.testclient import TestClient

from tests.test_auth import register_and_login


def _make_minimal_pdf(pages_text: list[str]) -> bytes:
    """Construct a valid multi-page PDF with real extractable text streams (no external deps)."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages, 3: Font
    page_obj_nums = []
    next_obj_num = 4
    page_entries = []
    for text in pages_text:
        page_num = next_obj_num
        content_num = next_obj_num + 1
        next_obj_num += 2
        page_obj_nums.append(page_num)
        escaped = (
            text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        )
        lines = escaped.split("\n")
        tj_ops = []
        y = 740
        for line in lines:
            tj_ops.append(f"BT /F1 11 Tf 50 {y} Td ({line}) Tj ET")
            y -= 16
        stream_data = "\n".join(tj_ops).encode("latin-1")
        page_entries.append((page_num, content_num, stream_data))

    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_nums)} >>\nendobj\n".encode(
            "latin-1"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for page_num, content_num, stream_data in page_entries:
        objects.append(
            f"{page_num} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_num} 0 R >>\nendobj\n".encode(
                "latin-1"
            )
        )
        objects.append(
            f"{content_num} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode(
                "latin-1"
            )
            + stream_data
            + b"\nendstream\nendobj\n"
        )

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))

    buf.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return buf.getvalue()


def test_upload_validation_rejects_bad_files(client: TestClient) -> None:
    mgr_token = register_and_login(
        client, "kb.mgr1@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # Empty file
    empty_res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        files={"file": ("empty.md", b"", "text/markdown")},
    )
    assert empty_res.status_code == 400

    # Unsupported extension
    exe_res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert exe_res.status_code == 400

    # Invalid PDF bytes
    bad_pdf = client.post(
        "/api/knowledge/upload",
        headers=headers,
        files={"file": ("broken.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert bad_pdf.status_code == 400


def test_pdf_markdown_csv_ingestion_and_rag_queries(client: TestClient) -> None:
    mgr_token = register_and_login(
        client, "kb.mgr2@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # 1. Upload Markdown with hierarchical headings & clauses
    md_content = (
        "# Billing & Refund Operations\n\n"
        "## Duplicate Billing Reversal\n"
        "Clause 2.1: Customers who experience duplicate renewal charges may request an immediate full refund within 14 days. "
        "Settlement takes 3 to 5 business days back to the original payment method.\n\n"
        "## Chargeback Arbitration\n"
        "Clause 2.4: A chargeback arbitration fee of $25 applies only when an unverified dispute is escalated.\n"
    ).encode("utf-8")

    md_res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Billing Refund Manual", "category": "billing"},
        files={"file": ("billing_manual.md", md_content, "text/markdown")},
    )
    assert md_res.status_code == 201, md_res.text
    md_doc = md_res.json()["document"]
    assert md_doc["chunk_count"] >= 2
    assert md_doc["version"] == 1

    # 2. Upload FAQ CSV with error codes
    csv_content = (
        "section,clause_id,question,answer\n"
        "Gateway Errors,ERR-402,What does error ERR-402 mean?,ERR-402 indicates a merchant settlement hold. Escalate to Tier-2 billing operations and do not promise instant reversal.\n"
        "Access Errors,ERR-509,How to resolve ERR-509?,ERR-509 means SSO certificate rotation is pending. Ask the admin to re-upload the IdP metadata XML.\n"
    ).encode("utf-8")

    csv_res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Error Code FAQ", "category": "operations"},
        files={"file": ("errors.csv", csv_content, "text/csv")},
    )
    assert csv_res.status_code == 201, csv_res.text
    csv_doc = csv_res.json()["document"]
    assert csv_doc["chunk_count"] == 2

    # 3. Upload real multi-page PDF
    pdf_bytes = _make_minimal_pdf(
        [
            "Section 1: Overview\nThis manual describes enterprise support SLA response commitments.",
            "Section 2: Escalation Windows\nClause 9.1: Critical P1 outages require an engineering bridge within 15 minutes.",
        ]
    )
    pdf_res = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Enterprise SLA Handbook", "category": "operations"},
        files={"file": ("sla_handbook.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_res.status_code == 201, pdf_res.text
    pdf_doc = pdf_res.json()["document"]
    assert pdf_doc["file_type"] == "pdf"
    assert pdf_doc["chunk_count"] >= 2

    # Exact policy term query
    exact_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "chargeback arbitration fee"},
    )
    assert exact_q.status_code == 200
    exact_data = exact_q.json()
    assert exact_data["supported"] is True
    assert exact_data["answer_suppressed"] is False
    assert exact_data["citations"][0]["doc_title"] == "Billing Refund Manual"
    assert exact_data["citations"][0]["section_title"] == "Chargeback Arbitration"
    assert exact_data["citations"][0]["clause_id"] == "2.4"

    # Natural language query
    nl_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "How long does it take to get money back after a duplicate renewal charge?"},
    )
    assert nl_q.status_code == 200
    nl_data = nl_q.json()
    assert nl_data["supported"] is True
    assert "3 to 5 business days" in nl_data["citations"][0]["snippet"]
    assert nl_data["citations"][0]["document_id"] == md_doc["id"]

    # Error code query
    code_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "Customer received error ERR-402 on payment"},
    )
    assert code_q.status_code == 200
    code_data = code_q.json()
    assert code_data["supported"] is True
    assert code_data["citations"][0]["doc_title"] == "Error Code FAQ"
    assert code_data["citations"][0]["clause_id"] == "ERR-402"
    assert "settlement hold" in code_data["citations"][0]["snippet"]

    # PDF citation with page number correctness
    pdf_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "engineering bridge response time for P1 outages"},
    )
    assert pdf_q.status_code == 200
    pdf_data = pdf_q.json()
    assert pdf_data["supported"] is True
    assert pdf_data["citations"][0]["doc_title"] == "Enterprise SLA Handbook"
    assert pdf_data["citations"][0]["page_number"] == 2

    # No-result query -> must suppress answer & log Knowledge Gap
    gap_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "lunar rover lithium battery warranty replacement procedure"},
    )
    assert gap_q.status_code == 200
    gap_data = gap_q.json()
    assert gap_data["supported"] is False
    assert gap_data["answer_suppressed"] is True
    assert gap_data["answer"] is None
    assert gap_data["citations"] == []
    assert gap_data["knowledge_gap_logged"] is True

    gaps_list = client.get("/api/knowledge/gaps", headers=headers)
    assert gaps_list.status_code == 200
    assert any(
        "lunar rover" in g["sample_query"].lower() for g in gaps_list.json()
    )


def test_conflicting_policies_versioning_reindex_and_delete(client: TestClient) -> None:
    mgr_token = register_and_login(
        client, "kb.mgr3@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    # Upload two conflicting active policy documents
    doc_a = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Standard Refund Policy", "category": "billing"},
        files={
            "file": (
                "standard.md",
                b"## Refund Window\nClause 1.0: Standard customers are eligible for full refunds within 14 days of purchase.",
                "text/markdown",
            )
        },
    ).json()["document"]

    doc_b = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Regional Refund Addendum", "category": "billing"},
        files={
            "file": (
                "regional.md",
                b"## Refund Window\nClause 1.0: Customers in EMEA are eligible for full refunds within 30 days of purchase.",
                "text/markdown",
            )
        },
    ).json()["document"]

    conflict_q = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "How many days are customers eligible for full refunds?"},
    )
    assert conflict_q.status_code == 200
    conflict_data = conflict_q.json()
    assert conflict_data["supported"] is True
    assert conflict_data["conflict_detected"] is True
    cited_ids = {c["document_id"] for c in conflict_data["citations"]}
    assert doc_a["id"] in cited_ids and doc_b["id"] in cited_ids

    # Replace Standard Refund Policy with v2 (updated text)
    replaced = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={
            "doc_title": "Standard Refund Policy",
            "category": "billing",
            "replace_document_id": doc_a["id"],
        },
        files={
            "file": (
                "standard_v2.md",
                b"## Updated Refund Window\nClause 2.0: Standard refunds now include instant wallet credit within 21 days.",
                "text/markdown",
            )
        },
    )
    assert replaced.status_code == 201
    replaced_doc = replaced.json()["document"]
    assert replaced_doc["id"] == doc_a["id"]
    assert replaced_doc["version"] == 2

    # Reindex
    reindex_res = client.post(
        "/api/knowledge/reindex",
        headers=headers,
        json={"document_id": doc_a["id"]},
    )
    assert reindex_res.status_code == 200
    assert reindex_res.json()["documents_reindexed"] == 1

    # Old text (14 days) must be gone; new text (21 days) must be retrieved
    after_replace = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "instant wallet credit within 21 days"},
    )
    assert after_replace.status_code == 200
    assert after_replace.json()["citations"][0]["version"] == 2
    assert "21 days" in after_replace.json()["citations"][0]["snippet"]

    # Delete doc_a and confirm retrieval no longer returns it
    del_res = client.delete(f"/api/knowledge/documents/{doc_a['id']}", headers=headers)
    assert del_res.status_code == 204

    docs_after = client.get("/api/knowledge/documents", headers=headers).json()
    assert all(d["id"] != doc_a["id"] for d in docs_after)


def test_rag_query_uses_gemini_when_configured_and_falls_back_cleanly(
    client: TestClient, monkeypatch
) -> None:
    from types import SimpleNamespace

    from app.services.copilot import llm_adapter

    mgr_token = register_and_login(
        client, "kb.gemini@pulsedesk.dev", "ManagerPass123", "manager"
    )
    headers = {"Authorization": f"Bearer {mgr_token}"}

    upload = client.post(
        "/api/knowledge/upload",
        headers=headers,
        data={"doc_title": "Gemini Test Policy", "category": "billing"},
        files={
            "file": (
                "policy.md",
                b"## Refund Policy\nClause 1.0: Duplicate charges are refunded in full within 14 days.",
                "text/markdown",
            )
        },
    )
    assert upload.status_code == 201

    monkeypatch.setattr(
        llm_adapter,
        "get_settings",
        lambda: SimpleNamespace(
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="test-gemini-key",
            GEMINI_MODEL="gemini-2.0-flash",
        ),
    )

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    calls: list[str] = []

    def _fake_post(url: str, json: dict, timeout: float):
        calls.append(url)
        return _FakeResp(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "You can get a full refund for duplicate charges within 14 days."
                                }
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(llm_adapter.httpx, "post", _fake_post)

    # 1. Standard /api/rag/query returns Gemini answer + citations
    res = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "What is the refund policy for duplicate charges?"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["supported"] is True
    assert (
        data["answer"]
        == "You can get a full refund for duplicate charges within 14 days."
    )
    assert len(data["citations"]) >= 1
    assert len(calls) == 1

    # 2. Streaming /api/rag/query/stream also streams Gemini answer
    stream_res = client.post(
        "/api/rag/query/stream",
        headers=headers,
        json={"query": "What is the refund policy for duplicate charges?"},
    )
    assert stream_res.status_code == 200
    assert (
        "You can get a full refund for duplicate charges within 14 days."
        in stream_res.text
    )

    # 3. Gemini failure falls back cleanly to extractive RAG answer
    def _failing_post(url: str, json: dict, timeout: float):
        raise RuntimeError("Gemini timeout")

    monkeypatch.setattr(llm_adapter.httpx, "post", _failing_post)
    fallback_res = client.post(
        "/api/rag/query",
        headers=headers,
        json={"query": "What is the refund policy for duplicate charges?"},
    )
    assert fallback_res.status_code == 200
    fallback_data = fallback_res.json()
    assert fallback_data["supported"] is True
    assert fallback_data["answer"] is not None
    assert "Gemini Test Policy" in fallback_data["answer"]

    # 4. Low-confidence / suppressed query must NOT call Gemini
    supp_calls: list[str] = []

    def _tracking_post(url: str, json: dict, timeout: float):
        supp_calls.append(url)
        return _fake_post(url, json, timeout)

    monkeypatch.setattr(llm_adapter.httpx, "post", _tracking_post)
    suppressed_res = client.post(
        "/api/rag/query",
        headers=headers,
        json={
            "query": "How do I reset my quantum flux capacitor?",
            "confidence_threshold": 0.99,
        },
    )
    assert suppressed_res.status_code == 200
    suppressed_data = suppressed_res.json()
    assert suppressed_data["answer_suppressed"] is True
    assert suppressed_data["answer"] is None
    assert supp_calls == []

