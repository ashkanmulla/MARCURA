"""
PDF ingestion module: extracts text and tables per page using PyMuPDF and pdfplumber.
Preserves page numbers for citation tracing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

import pdfplumber
from loguru import logger


@dataclass
class PageContent:
    """Raw content extracted from a single PDF page."""
    page_number: int  # 1-based
    text: str
    tables: List[dict] = field(default_factory=list)  # list of {headers, rows, markdown}
    section_hint: Optional[str] = None  # detected section heading


def extract_pdf(pdf_path: Path) -> List[PageContent]:
    """
    Extract text + tables from every page of the PDF.

    Returns a list of PageContent (one per page) with:
      - text: cleaned raw text
      - tables: list of tables as markdown strings
      - section_hint: the last section/subsection heading seen on the page
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    logger.info(f"Extracting PDF: {pdf_path}")
    pages: List[PageContent] = []

    # Extract text via PyMuPDF (fast + accurate) or fallback to pdfplumber
    raw_texts: List[str] = []
    if fitz is not None:
        try:
            doc = fitz.open(str(pdf_path))
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                text = page.get_text("text")
                raw_texts.append(text)
            doc.close()
        except Exception as e:
            logger.warning(f"PyMuPDF extraction failed: {e}. Falling back to pdfplumber.")
            raw_texts = []
    
    # Fallback to pdfplumber if PyMuPDF not available or failed
    if not raw_texts:
        try:
            with pdfplumber.open(str(pdf_path)) as pdf:
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    raw_texts.append(text)
        except Exception as e:
            logger.error(f"Both text extraction methods failed: {e}")
            raise

    # Extract tables via pdfplumber (better table parsing)
    tables_by_page: dict[int, List[dict]] = {}
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page_idx, page in enumerate(pdf.pages):
                extracted = page.extract_tables()
                page_tables = []
                for tbl in extracted:
                    if not tbl or len(tbl) < 2:
                        continue
                    headers = [str(c).strip() if c else "" for c in tbl[0]]
                    rows = []
                    for row in tbl[1:]:
                        cleaned = [str(c).strip() if c else "" for c in row]
                        rows.append(cleaned)
                    markdown = _table_to_markdown(headers, rows)
                    page_tables.append({
                        "headers": headers,
                        "rows": rows,
                        "markdown": markdown,
                    })
                tables_by_page[page_idx] = page_tables
    except Exception as e:
        logger.warning(f"pdfplumber table extraction failed: {e}. Continuing without tables.")

    # Combine into PageContent
    section_pattern = re.compile(
        r"(SECTION\s+\d+|^\d+\.\d+(?:\.\d+)?\s+[A-Z][A-Z\s/&]+|^[A-Z][A-Z\s]+DUES|^DEFINITIONS)",
        re.MULTILINE,
    )
    current_section: Optional[str] = None

    for page_idx, text in enumerate(raw_texts):
        page_num = page_idx + 1  # 1-based

        # Detect section heading
        matches = section_pattern.findall(text)
        if matches:
            current_section = matches[-1].strip()

        page_tables = tables_by_page.get(page_idx, [])

        pages.append(
            PageContent(
                page_number=page_num,
                text=_clean_text(text),
                tables=page_tables,
                section_hint=current_section,
            )
        )

    logger.info(f"Extracted {len(pages)} pages from '{pdf_path.name}'")
    return pages


def _clean_text(text: str) -> str:
    """Remove excessive whitespace and artifact characters."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = text.strip()
    return text


def _table_to_markdown(headers: List[str], rows: List[List[str]]) -> str:
    """Convert extracted table to markdown format."""
    if not headers and not rows:
        return ""

    # Build header row
    col_count = max(len(headers), max((len(r) for r in rows), default=0))
    headers = headers + [""] * (col_count - len(headers))

    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("| " + " | ".join(["---"] * col_count) + " |")
    for row in rows:
        row = row + [""] * (col_count - len(row))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)
