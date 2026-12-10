from dataclasses import dataclass, field
import csv
import hashlib
import io
import re
from typing import Any

from pypdf import PdfReader

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
SUPPORTED_EXTENSIONS = {".pdf", ".md", ".markdown", ".csv"}

HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
PDF_SECTION_RE = re.compile(
    r"^(?:(?:Section|Article|Policy)\s+[\dA-Za-z.\-]+[:\-\s]+.+|\d+(?:\.\d+)*\s+[A-Z][^\n]{3,80})$"
)
CLAUSE_RE = re.compile(
    r"(?:Clause|Policy|Rule|Section)\s*([A-Za-z0-9.\-]+)|\b(ERR[-_]\d+|E[-_]\d+|CODE[-_]\d+)\b",
    re.IGNORECASE,
)


class DocumentValidationError(ValueError):
    """Raised when an uploaded knowledge base file fails validation."""


@dataclass
class ParsedChunk:
    chunk_index: int
    content: str
    token_count: int
    section_title: str | None = None
    parent_heading: str | None = None
    clause_id: str | None = None
    page_number: int | None = None
    metadata_json: dict[str, Any] = field(default_factory=dict)


@dataclass
class IngestionResult:
    file_type: str
    checksum: str
    file_size_bytes: int
    raw_content: str
    chunks: list[ParsedChunk]


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def _detect_clause_id(text: str) -> str | None:
    match = CLAUSE_RE.search(text)
    if not match:
        return None
    return (match.group(1) or match.group(2) or "").strip() or None


def detect_file_type(filename: str, content_type: str | None = None) -> str:
    lower = (filename or "").strip().lower()
    if lower.endswith(".pdf"):
        return "pdf"
    if lower.endswith(".md") or lower.endswith(".markdown"):
        return "markdown"
    if lower.endswith(".csv"):
        return "csv"
    if content_type:
        ct = content_type.lower()
        if "pdf" in ct:
            return "pdf"
        if "csv" in ct:
            return "csv"
        if "markdown" in ct:
            return "markdown"
    raise DocumentValidationError(
        "Unsupported file type. Allowed formats: PDF (.pdf), Markdown (.md, .markdown), FAQ CSV (.csv)."
    )


def _split_long_section(
    body: str,
    section_title: str | None,
    parent_heading: str | None,
    page_number: int | None,
    max_chars: int = 1200,
) -> list[ParsedChunk]:
    """Split a section while keeping policy clauses and numbered rules intact."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body.strip()) if p.strip()]
    if not paragraphs:
        return []

    chunks: list[ParsedChunk] = []
    buffer: list[str] = []
    buffer_len = 0

    def flush() -> None:
        nonlocal buffer, buffer_len
        if not buffer:
            return
        combined = "\n\n".join(buffer).strip()
        heading_prefix = f"[{section_title}]\n" if section_title else ""
        full_text = f"{heading_prefix}{combined}" if not combined.startswith("[") else combined
        clause = _detect_clause_id(full_text)
        chunks.append(
            ParsedChunk(
                chunk_index=0,
                content=full_text,
                token_count=_estimate_tokens(full_text),
                section_title=section_title,
                parent_heading=parent_heading,
                clause_id=clause,
                page_number=page_number,
                metadata_json={
                    "section_title": section_title,
                    "parent_heading": parent_heading,
                    "clause_id": clause,
                    "page_number": page_number,
                },
            )
        )
        buffer = []
        buffer_len = 0

    for para in paragraphs:
        if buffer and (buffer_len + len(para) + 2 > max_chars):
            flush()
        buffer.append(para)
        buffer_len += len(para) + 2

    flush()
    return chunks


def parse_markdown_chunks(text: str) -> list[ParsedChunk]:
    lines = text.replace("\r\n", "\n").split("\n")
    heading_stack: dict[int, str] = {}
    sections: list[tuple[str | None, str | None, list[str]]] = []

    current_section: str | None = None
    current_parent: str | None = None
    current_lines: list[str] = []

    for line in lines:
        m = HEADING_RE.match(line)
        if m:
            if current_lines and "\n".join(current_lines).strip():
                sections.append((current_section, current_parent, current_lines))
                current_lines = []

            level = len(m.group(1))
            title = m.group(2).strip()
            heading_stack[level] = title
            for deeper in [k for k in list(heading_stack.keys()) if k > level]:
                del heading_stack[deeper]

            parent_levels = sorted(k for k in heading_stack if k < level)
            current_parent = heading_stack[parent_levels[-1]] if parent_levels else None
            current_section = title
        else:
            current_lines.append(line)

    if current_lines and "\n".join(current_lines).strip():
        sections.append((current_section, current_parent, current_lines))

    if not sections and text.strip():
        sections.append((None, None, lines))

    all_chunks: list[ParsedChunk] = []
    for sec_title, parent, sec_lines in sections:
        body = "\n".join(sec_lines).strip()
        if not body:
            continue
        all_chunks.extend(
            _split_long_section(
                body=body,
                section_title=sec_title,
                parent_heading=parent,
                page_number=None,
            )
        )

    for idx, ch in enumerate(all_chunks):
        ch.chunk_index = idx
    return all_chunks


def parse_pdf_chunks(content_bytes: bytes) -> tuple[str, list[ParsedChunk]]:
    if not content_bytes.lstrip().startswith(b"%PDF-"):
        raise DocumentValidationError("Invalid PDF file signature.")

    try:
        reader = PdfReader(io.BytesIO(content_bytes))
    except Exception as exc:
        raise DocumentValidationError(f"Failed to read PDF file: {exc}") from exc

    if len(reader.pages) == 0:
        raise DocumentValidationError("PDF contains zero pages.")

    raw_pages: list[str] = []
    all_chunks: list[ParsedChunk] = []
    active_section: str | None = None

    for page_idx, page in enumerate(reader.pages, start=1):
        extracted = (page.extract_text() or "").replace("\r\n", "\n").strip()
        if not extracted:
            continue
        raw_pages.append(f"--- Page {page_idx} ---\n{extracted}")

        lines = extracted.split("\n")
        section_lines: list[str] = []
        for line in lines:
            stripped = line.strip()
            heading_match = HEADING_RE.match(stripped)
            if heading_match:
                if section_lines:
                    all_chunks.extend(
                        _split_long_section(
                            "\n".join(section_lines),
                            section_title=active_section or f"Page {page_idx}",
                            parent_heading=None,
                            page_number=page_idx,
                        )
                    )
                    section_lines = []
                active_section = heading_match.group(2).strip()
            elif PDF_SECTION_RE.match(stripped):
                if section_lines:
                    all_chunks.extend(
                        _split_long_section(
                            "\n".join(section_lines),
                            section_title=active_section or f"Page {page_idx}",
                            parent_heading=None,
                            page_number=page_idx,
                        )
                    )
                    section_lines = []
                active_section = stripped
            else:
                section_lines.append(line)

        if section_lines:
            all_chunks.extend(
                _split_long_section(
                    "\n".join(section_lines),
                    section_title=active_section or f"Page {page_idx}",
                    parent_heading=None,
                    page_number=page_idx,
                )
            )

    raw_text = "\n\n".join(raw_pages).strip()
    if not raw_text or not all_chunks:
        raise DocumentValidationError(
            "PDF contains no extractable text (scanned image-only PDFs require OCR)."
        )

    for idx, ch in enumerate(all_chunks):
        ch.chunk_index = idx
    return raw_text, all_chunks


def parse_csv_faq_chunks(text: str) -> list[ParsedChunk]:
    cleaned = text.lstrip("\ufeff").strip()
    if not cleaned:
        raise DocumentValidationError("CSV file is empty.")

    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise DocumentValidationError("CSV file is missing a header row.")

    chunks: list[ParsedChunk] = []
    for row_idx, row in enumerate(reader, start=1):
        normalized = {
            (k or "").strip().lower(): (v or "").strip()
            for k, v in row.items()
            if k is not None
        }
        question = (
            normalized.get("question")
            or normalized.get("q")
            or normalized.get("prompt")
            or normalized.get("title")
            or ""
        )
        answer = (
            normalized.get("answer")
            or normalized.get("a")
            or normalized.get("response")
            or normalized.get("resolution")
            or ""
        )
        section = (
            normalized.get("section")
            or normalized.get("category")
            or normalized.get("topic")
            or f"FAQ Entry {row_idx}"
        )
        clause = (
            normalized.get("clause_id")
            or normalized.get("policy_id")
            or normalized.get("error_code")
            or normalized.get("code")
            or None
        )

        if not question and not answer:
            joined = " | ".join(f"{k}: {v}" for k, v in normalized.items() if v)
            if not joined:
                continue
            body = f"[{section}]\n{joined}"
        else:
            clause_line = f"Clause/Code: {clause}\n" if clause else ""
            body = f"[{section}]\n{clause_line}Q: {question}\nA: {answer}".strip()

        detected_clause = clause or _detect_clause_id(body)
        chunks.append(
            ParsedChunk(
                chunk_index=len(chunks),
                content=body,
                token_count=_estimate_tokens(body),
                section_title=section,
                parent_heading="FAQ",
                clause_id=detected_clause,
                page_number=None,
                metadata_json={
                    "section_title": section,
                    "parent_heading": "FAQ",
                    "clause_id": detected_clause,
                    "row_number": row_idx,
                },
            )
        )

    if not chunks:
        raise DocumentValidationError("FAQ CSV contains no non-empty rows.")
    return chunks


def validate_and_extract(
    filename: str,
    content_bytes: bytes,
    content_type: str | None = None,
) -> IngestionResult:
    if not content_bytes:
        raise DocumentValidationError("Uploaded file is empty.")
    if len(content_bytes) > MAX_UPLOAD_BYTES:
        raise DocumentValidationError(
            f"File exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )

    file_type = detect_file_type(filename, content_type)
    checksum = hashlib.sha256(content_bytes).hexdigest()

    if file_type == "pdf":
        raw_content, chunks = parse_pdf_chunks(content_bytes)
    else:
        try:
            decoded = content_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentValidationError(
                "Text-based files (Markdown/CSV) must be valid UTF-8 encoded."
            ) from exc

        if not decoded.strip():
            raise DocumentValidationError("Uploaded document contains only whitespace.")

        raw_content = decoded
        if file_type == "csv":
            chunks = parse_csv_faq_chunks(decoded)
        else:
            chunks = parse_markdown_chunks(decoded)

    if not chunks:
        raise DocumentValidationError("No indexable content chunks could be extracted.")

    return IngestionResult(
        file_type=file_type,
        checksum=checksum,
        file_size_bytes=len(content_bytes),
        raw_content=raw_content,
        chunks=chunks,
    )


def rechunk_raw_content(raw_content: str, file_type: str) -> list[ParsedChunk]:
    """Re-parse and re-chunk stored raw_content during re-indexing."""
    if not raw_content or not raw_content.strip():
        return []
    if file_type == "csv":
        return parse_csv_faq_chunks(raw_content)
    if file_type == "pdf":
        # Raw content stored from PDF includes `--- Page N ---` markers
        page_blocks = re.split(r"---\s*Page\s+(\d+)\s*---\n", raw_content)
        if len(page_blocks) >= 3:
            chunks: list[ParsedChunk] = []
            for idx in range(1, len(page_blocks), 2):
                page_num = int(page_blocks[idx])
                page_text = page_blocks[idx + 1].strip()
                if page_text:
                    for ch in parse_markdown_chunks(page_text):
                        ch.page_number = page_num
                        ch.metadata_json["page_number"] = page_num
                        chunks.append(ch)
            for i, ch in enumerate(chunks):
                ch.chunk_index = i
            if chunks:
                return chunks
    return parse_markdown_chunks(raw_content)
