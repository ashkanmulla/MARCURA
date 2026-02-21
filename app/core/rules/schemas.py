"""
Pydantic schemas for structured rule extraction results.
These are the canonical data shapes LLM output is validated against.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class Citation(BaseModel):
    page: int
    section: Optional[str] = None
    quote: str
    confidence: float = Field(ge=0.0, le=1.0)


class RateTable(BaseModel):
    """Rate that may vary by vessel size band."""
    port: Optional[str] = None  # None = applies to all ports
    min_tonnage: Optional[float] = None
    max_tonnage: Optional[float] = None
    base_fee: Optional[float] = None
    incremental_rate: Optional[float] = None  # per unit
    incremental_unit: Optional[float] = None  # unit size (e.g. 100 tons)
    minimum_fee: Optional[float] = None
    maximum_fee: Optional[float] = None


class ExtractedRule(BaseModel):
    """
    Structured rule schema produced by the LLM extractor.
    Deterministic calculators consume this; rates must NOT be hardcoded elsewhere.
    """
    due_name: str
    basis: str  # e.g. "gross_tonnage", "loa_meters", "per_service", "per_gt"
    billing_unit: str  # e.g. "per_100_tons", "per_gt", "per_metre", "per_service"
    rate_tables: List[RateTable] = Field(default_factory=list)
    # Simple single-rate fallback
    flat_rate: Optional[float] = None
    flat_unit: Optional[str] = None  # what the flat_rate covers

    conditions: List[Dict[str, Any]] = Field(default_factory=list)
    surcharges: List[Dict[str, Any]] = Field(default_factory=list)
    reductions: List[Dict[str, Any]] = Field(default_factory=list)
    exemptions: List[str] = Field(default_factory=list)

    min_fee: Optional[float] = None
    max_fee: Optional[float] = None
    vat_applicable: bool = True
    port_specific: bool = False
    applicable_ports: List[str] = Field(default_factory=list)

    currency: str = "ZAR"
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    source_citations: List[Citation] = Field(default_factory=list)
    notes: str = ""

    # For multi-movement dues (e.g. pilotage = num_operations × rate)
    multiplier_field: Optional[str] = None  # vessel_profile field name
    default_multiplier: int = 1


class LineItem(BaseModel):
    """Single computed due line item in the /ask response."""
    name: str
    amount: Optional[float]  # None if could not compute
    formula_steps: List[str] = Field(default_factory=list)
    inputs_used: Dict[str, Any] = Field(default_factory=dict)
    citations: List[Citation] = Field(default_factory=list)
    extracted_rule: Optional[Dict[str, Any]] = None  # included when debug=True
    confidence: float = 1.0
    warnings: List[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    port: str
    currency: str
    include_vat: bool
    line_items: List[LineItem]
    total: float
    assumptions: List[str]
    warnings: List[str]
    retrieval_debug: Optional[Dict[str, Any]] = None
