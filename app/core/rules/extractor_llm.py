"""
LLM-driven rule extractor.
Given retrieved evidence chunks, asks an LLM to produce a structured ExtractedRule JSON.
Supports: Ollama (primary), OpenAI, Gemini, and a Regex fallback (no LLM key).
"""
from __future__ import annotations

import json
import re
from typing import List, Tuple, Optional
from loguru import logger
from tenacity import retry, stop_after_attempt, wait_exponential

from app.core.ingestion.chunker import Chunk
from app.core.rules.schemas import ExtractedRule, Citation, RateTable
from app.config import get_settings


EXTRACTION_PROMPT_TEMPLATE = """You are a maritime tariff analyst. 
Analyse the following extracted sections from the Transnet National Ports Authority Tariff Book and produce a structured JSON schema for computing the "{due_name}" at the port of "{port}".

EVIDENCE FROM TARIFF BOOK:
---
{evidence_text}
---

VESSEL PROFILE (for context only, do not compute yet):
- Gross Tonnage (GT): {gross_tonnage}
- Length Overall (LOA): {loa} metres
- Port: {port}

TASK: Extract the tariff rule for "{due_name}" and output ONLY a valid JSON object with this exact schema:
{{
  "due_name": "{due_name}",
  "basis": "gross_tonnage | loa_meters | per_service | per_gt | dwt",
  "billing_unit": "per_100_tons | per_gt | per_metre | per_service | per_24h",
  "rate_tables": [
    {{
      "port": "Durban or null for all ports",
      "min_tonnage": null,
      "max_tonnage": null,
      "base_fee": 0.0,
      "incremental_rate": 0.0,
      "incremental_unit": 100,
      "minimum_fee": null,
      "maximum_fee": null
    }}
  ],
  "flat_rate": null,
  "flat_unit": null,
  "conditions": [],
  "surcharges": [
    {{"type": "outside_working_hours", "percentage": 25, "description": "..."}}
  ],
  "reductions": [
    {{"type": "vessel_category", "percentage": 35, "description": "..."}}
  ],
  "exemptions": [],
  "min_fee": null,
  "max_fee": null,
  "vat_applicable": true,
  "port_specific": false,
  "applicable_ports": [],
  "confidence": 0.85,
  "multiplier_field": null,
  "default_multiplier": 1,
  "notes": "any important notes"
}}

CRITICAL RULES:
1. Extract ONLY from the evidence above - never use outside knowledge for rates.
2. Rates must be exact numbers from the text (e.g., 117.08, not "approximately 117").
3. If the evidence doesn't clearly support a rate, set confidence < 0.5.
4. For port-specific rates (e.g., Durban vs Richards Bay), create separate rate_table entries per port.
5. For Light Dues: billing_unit = "per_100_tons", basis = "gross_tonnage".
6. For VTS: billing_unit = "per_gt" (per individual GT unit), not per 100.
7. For Pilotage: include both basic_fee and per_100_tons incremental rate. multiplier_field = "num_operations".
8. For Towage: rate_tables must reflect vessel tonnage bands. multiplier_field = "num_operations".
9. For Running Lines: per_service rate. multiplier_field = "num_operations".

Output ONLY the JSON object, no markdown, no explanation."""


class LLMExtractor:
    """Extracts structured tariff rules from evidence using LLM or regex fallback."""

    def __init__(self):
        self.settings = get_settings()
        self._provider = self.settings.llm_provider

    def extract_rule(
        self,
        due_name: str,
        evidence: List[Tuple[Chunk, float, str]],
        port: str,
        vessel_context: dict,
    ) -> ExtractedRule:
        """
        Extract structured rule from evidence chunks.

        Args:
            due_name: e.g. "Light Dues"
            evidence: list of (Chunk, score, query)
            port: e.g. "Durban"
            vessel_context: relevant vessel fields

        Returns:
            ExtractedRule with rates, conditions, citations
        """
        if not evidence:
            logger.warning(f"No evidence for '{due_name}', returning low-confidence rule")
            return ExtractedRule(
                due_name=due_name,
                basis="unknown",
                billing_unit="unknown",
                confidence=0.1,
                notes="No evidence retrieved from index",
            )

        # Build evidence text
        evidence_text = self._format_evidence(evidence[:10])

        # Build citations from evidence
        citations = self._build_citations(evidence[:5])

        # Try LLM extraction
        raw_json = None
        try:
            if self._provider == "ollama":
                raw_json = self._extract_ollama(due_name, port, evidence_text, vessel_context)
            elif self._provider == "openai" and self.settings.openai_api_key:
                raw_json = self._extract_openai(due_name, port, evidence_text, vessel_context)
            elif self._provider == "gemini" and self.settings.gemini_api_key:
                raw_json = self._extract_gemini(due_name, port, evidence_text, vessel_context)
        except Exception as e:
            logger.warning(f"LLM extraction failed for '{due_name}': {e}")

        # Parse LLM output
        if raw_json:
            rule = self._parse_llm_output(raw_json, due_name, citations)
            if rule:
                return rule

        # Fallback: regex-based extraction
        logger.warning(f"Falling back to regex extraction for '{due_name}'")
        return self._regex_fallback(due_name, evidence_text, citations)

    # -------------------------------------------------------
    # LLM Backends
    # -------------------------------------------------------
    def _extract_ollama(
        self, due_name: str, port: str, evidence_text: str, vessel_context: dict
    ) -> Optional[str]:
        """Call local Ollama model."""
        import ollama

        prompt = EXTRACTION_PROMPT_TEMPLATE.format(
            due_name=due_name,
            port=port,
            evidence_text=evidence_text[:6000],
            gross_tonnage=vessel_context.get("gross_tonnage", "N/A"),
            loa=vessel_context.get("loa_meters", "N/A"),
        )

        logger.debug(f"Calling Ollama model: {self.settings.ollama_model}")
        client = ollama.Client(host=self.settings.ollama_base_url)
        response = client.generate(
            model=self.settings.ollama_model,
            prompt=prompt,
            options={"temperature": 0.0, "num_predict": 2000},
        )
        return response.get("response", "")

    def _extract_openai(
        self, due_name: str, port: str, evidence_text: str, vessel_context: dict
    ) -> Optional[str]:
        """Call OpenAI API."""
        from openai import OpenAI

        prompt = EXTRACTION_PROMPT_TEMPLATE.format(
            due_name=due_name,
            port=port,
            evidence_text=evidence_text[:6000],
            gross_tonnage=vessel_context.get("gross_tonnage", "N/A"),
            loa=vessel_context.get("loa_meters", "N/A"),
        )
        client = OpenAI(api_key=self.settings.openai_api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=1500,
        )
        return resp.choices[0].message.content

    def _extract_gemini(
        self, due_name: str, port: str, evidence_text: str, vessel_context: dict
    ) -> Optional[str]:
        """Call Google Gemini API."""
        import google.generativeai as genai

        genai.configure(api_key=self.settings.gemini_api_key)
        model = genai.GenerativeModel("gemini-1.5-flash")
        prompt = EXTRACTION_PROMPT_TEMPLATE.format(
            due_name=due_name,
            port=port,
            evidence_text=evidence_text[:6000],
            gross_tonnage=vessel_context.get("gross_tonnage", "N/A"),
            loa=vessel_context.get("loa_meters", "N/A"),
        )
        resp = model.generate_content(prompt)
        return resp.text

    # -------------------------------------------------------
    # Helpers
    # -------------------------------------------------------
    def _format_evidence(self, evidence: List[Tuple[Chunk, float, str]]) -> str:
        parts = []
        for chunk, score, query in evidence:
            pages = ",".join(str(p) for p in chunk.page_numbers)
            section = chunk.subsection or chunk.section or "?"
            parts.append(
                f"[Page {pages} | Section {section} | Score {score:.3f}]\n{chunk.text}"
            )
        return "\n\n---\n\n".join(parts)

    def _build_citations(self, evidence: List[Tuple[Chunk, float, str]]) -> List[Citation]:
        citations = []
        for chunk, score, _ in evidence:
            snippet = chunk.text[:200].replace("\n", " ").strip()
            page = chunk.page_numbers[0] if chunk.page_numbers else 0
            citations.append(
                Citation(
                    page=page,
                    section=chunk.subsection or chunk.section,
                    quote=snippet,
                    confidence=round(min(score, 1.0), 3),
                )
            )
        return citations[:5]

    def _parse_llm_output(
        self, raw: str, due_name: str, citations: List[Citation]
    ) -> Optional[ExtractedRule]:
        """Parse LLM JSON output into ExtractedRule."""
        # Strip markdown code fences if present
        raw = re.sub(r"```(?:json)?", "", raw).strip()
        raw = raw.strip("`").strip()

        # Find JSON object
        match = re.search(r"\{[\s\S]+\}", raw)
        if not match:
            logger.warning("No JSON object found in LLM output")
            return None

        try:
            data = json.loads(match.group())
        except json.JSONDecodeError as e:
            logger.warning(f"JSON parse error: {e}")
            return None

        # Map rate_tables
        rate_tables = []
        for rt in data.get("rate_tables", []):
            rate_tables.append(
                RateTable(
                    port=rt.get("port"),
                    min_tonnage=rt.get("min_tonnage"),
                    max_tonnage=rt.get("max_tonnage"),
                    base_fee=rt.get("base_fee"),
                    incremental_rate=rt.get("incremental_rate"),
                    incremental_unit=rt.get("incremental_unit", 100),
                    minimum_fee=rt.get("minimum_fee"),
                    maximum_fee=rt.get("maximum_fee"),
                )
            )

        rule = ExtractedRule(
            due_name=data.get("due_name", due_name),
            basis=data.get("basis", "gross_tonnage"),
            billing_unit=data.get("billing_unit", "per_100_tons"),
            rate_tables=rate_tables,
            flat_rate=data.get("flat_rate"),
            flat_unit=data.get("flat_unit"),
            conditions=data.get("conditions", []),
            surcharges=data.get("surcharges", []),
            reductions=data.get("reductions", []),
            exemptions=data.get("exemptions", []),
            min_fee=data.get("min_fee"),
            max_fee=data.get("max_fee"),
            vat_applicable=data.get("vat_applicable", True),
            port_specific=data.get("port_specific", False),
            applicable_ports=data.get("applicable_ports", []),
            confidence=float(data.get("confidence", 0.5)),
            multiplier_field=data.get("multiplier_field"),
            default_multiplier=int(data.get("default_multiplier", 1)),
            notes=data.get("notes", ""),
            source_citations=citations,
        )
        logger.info(
            f"Extracted rule '{due_name}': confidence={rule.confidence:.2f}, "
            f"rate_tables={len(rule.rate_tables)}"
        )
        return rule

    def _regex_fallback(
        self, due_name: str, evidence_text: str, citations: List[Citation]
    ) -> ExtractedRule:
        """
        Fallback regex extractor when LLM is unavailable.
        Extracts rates using pattern matching on the evidence text.
        Returns low-confidence rule.
        """
        # Extract any numbers that look like tariff rates (e.g. "117.08", "R 192.73")
        number_pattern = re.compile(r"(?<!\d)(\d{1,3}(?:\s?\d{3})*(?:\.\d{1,2})?)")
        numbers = [float(n.replace(" ", "")) for n in number_pattern.findall(evidence_text)]

        rate_tables = []
        if numbers:
            # Heuristic: the most common reasonable rate is what we want
            plausible = [n for n in numbers if 1.0 < n < 200_000]
            if plausible:
                rate_tables.append(
                    RateTable(
                        base_fee=plausible[0] if plausible else None,
                        incremental_rate=plausible[1] if len(plausible) > 1 else None,
                        incremental_unit=100,
                    )
                )

        return ExtractedRule(
            due_name=due_name,
            basis="gross_tonnage",
            billing_unit="per_100_tons",
            rate_tables=rate_tables,
            confidence=0.3,
            notes="Regex fallback — LLM unavailable. Results may be inaccurate.",
            source_citations=citations,
        )
