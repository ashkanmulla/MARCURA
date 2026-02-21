"""
Chunker: splits extracted PDF pages into semantic chunks by section/subsection.
Preserves metadata: page numbers, section, chunk_type (text/table).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional
from uuid import uuid4

from loguru import logger

from app.core.ingestion.pdf_loader import PageContent


@dataclass
class Chunk:
    """A single retrievable unit from the tariff book."""
    chunk_id: str
    text: str
    page_numbers: List[int]
    section: Optional[str]
    subsection: Optional[str]
    title: Optional[str]
    chunk_type: str  # "text" | "table" | "mixed"
    char_count: int = 0
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        self.char_count = len(self.text)


# Known section headings and their canonical names for the tariff book
SECTION_CANONICAL = {
    "1.1": "Light Dues",
    "1.1.1": "Light Dues",
    "1.2": "SAMSA Levy",
    "2.1": "VTS Charges",
    "3.2": "Marine Services Incentive",
    "3.3": "Pilotage Services",
    "3.4": "Survey Small Vessels",
    "3.5": "Pilotage Exemption Certificate",
    "3.6": "Tugs Vessel Assistance",
    "3.7": "Miscellaneous Tug Services",
    "3.8": "Berthing Services",
    "3.9": "Running of Vessel Lines",
    "3.10": "Hire Marine Equipment",
    "4.1": "Port Fees on Vessels",
    "4.1.1": "Port Dues",
    "4.1.2": "Berth Dues",
    "4.2": "Port Dues Small Vessels",
    "4.3": "Miscellaneous Services",
    "4.5": "Fresh Water",
    "7.1": "Breakbulk Cargo Dues",
    "7.2": "Dry Bulk Cargo Dues",
    "7.3": "Liquid Bulk Cargo Dues",
    "7.4": "Container Dues",
    "7.5": "Coastwise Cargo Dues",
}

# Patterns to detect section headings in text
SECTION_HEADING_RE = re.compile(
    r"(?m)^(?P<num>(?:SECTION\s+\d+|\d+\.\d+(?:\.\d+)?))\s*[\n\r]?\s*(?P<title>[A-Z][^\n]{5,80})",
)


def chunk_pages(pages: List[PageContent], max_chunk_chars: int = 2000) -> List[Chunk]:
    """
    Convert extracted page contents into retrievable chunks.

    Strategy:
    1. Detect section headings to split by logical section.
    2. Keep tables as separate chunks with reference to surrounding text.
    3. Split oversized text chunks at paragraph boundaries.
    """
    chunks: List[Chunk] = []
    current_section = None
    current_subsection = None
    current_title = None
    buffer_text = ""
    buffer_pages: List[int] = []

    def flush_buffer(chunk_type="text"):
        nonlocal buffer_text, buffer_pages
        if buffer_text.strip():
            for sub_chunk in _split_by_size(buffer_text.strip(), max_chunk_chars):
                chunks.append(
                    Chunk(
                        chunk_id=str(uuid4()),
                        text=sub_chunk,
                        page_numbers=list(set(buffer_pages)),
                        section=current_section,
                        subsection=current_subsection,
                        title=current_title,
                        chunk_type=chunk_type,
                        metadata={
                            "canonical": SECTION_CANONICAL.get(
                                current_subsection or current_section or "", ""
                            )
                        },
                    )
                )
        buffer_text = ""
        buffer_pages = []

    for page in pages:
        page_text = page.text

        # Split page text by section headings
        parts = _split_by_headings(page_text)

        for part_type, content, section_num, section_title in parts:
            if section_num:
                flush_buffer()
                # Determine if this is section or subsection
                if section_num.startswith("SECTION"):
                    current_section = section_num
                    current_subsection = None
                else:
                    if section_num.count(".") == 0:
                        current_section = section_num
                        current_subsection = None
                    else:
                        current_subsection = section_num
                current_title = section_title

            buffer_text += "\n" + content
            buffer_pages.append(page.page_number)

        # Add tables as separate chunks
        for tbl in page.tables:
            if tbl.get("markdown"):
                flush_buffer()
                # Include surrounding context
                table_text = f"[TABLE from section {current_subsection or current_section}]\n{tbl['markdown']}"
                chunks.append(
                    Chunk(
                        chunk_id=str(uuid4()),
                        text=table_text,
                        page_numbers=[page.page_number],
                        section=current_section,
                        subsection=current_subsection,
                        title=current_title,
                        chunk_type="table",
                        metadata={
                            "canonical": SECTION_CANONICAL.get(
                                current_subsection or current_section or "", ""
                            )
                        },
                    )
                )

    flush_buffer()
    logger.info(f"Created {len(chunks)} chunks from {len(pages)} pages")
    return chunks


def _split_by_headings(text: str):
    """
    Split text by section headings.
    Returns list of (type, content, section_num, section_title).
    """
    results = []
    last_end = 0
    last_section_num = None
    last_section_title = None

    for m in SECTION_HEADING_RE.finditer(text):
        # Content before this heading
        before = text[last_end : m.start()].strip()
        if before:
            results.append(("text", before, last_section_num, last_section_title))

        last_section_num = m.group("num").strip()
        last_section_title = m.group("title").strip()
        last_end = m.end()

    # Remaining text
    remaining = text[last_end:].strip()
    if remaining:
        results.append(("text", remaining, last_section_num, last_section_title))

    # If no headings found, return whole text
    if not results:
        results.append(("text", text.strip(), None, None))

    return results


def _split_by_size(text: str, max_chars: int) -> List[str]:
    """Split text into chunks of max_chars at paragraph boundaries."""
    if len(text) <= max_chars:
        return [text]

    paragraphs = re.split(r"\n\n+", text)
    chunks = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current = (current + "\n\n" + para).strip()
        else:
            if current:
                chunks.append(current)
            # If single para is too large, split by sentence
            if len(para) > max_chars:
                sentences = re.split(r"(?<=[.!?])\s+", para)
                current = ""
                for sent in sentences:
                    if len(current) + len(sent) + 1 <= max_chars:
                        current = (current + " " + sent).strip()
                    else:
                        if current:
                            chunks.append(current)
                        current = sent
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks if chunks else [text]
