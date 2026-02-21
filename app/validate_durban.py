"""
CLI validation script: imports PDF → computes Durban dues → compares to ground truth.
Usage: python -m app.validate_durban --pdf path/to/Port_Tariff.pdf
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from loguru import logger
from rich.console import Console

# Configure logging
logger.remove()
logger.add(sys.stderr, level="WARNING")

console = Console()


DEFAULT_VESSEL_PROFILE = {
    "vessel_metadata": {
        "name": "SUDESTADA",
        "built_year": 2010,
        "flag": "MLT - Malta",
        "classification_society": "Registro Italiano Navale",
    },
    "technical_specs": {
        "type": "Bulk Carrier",
        "dwt": 93274,
        "gross_tonnage": 51300,
        "net_tonnage": 31192,
        "loa_meters": 229.2,
        "beam_meters": 38.0,
        "moulded_depth_meters": 20.7,
        "lbp_meters": 222.0,
    },
    "operational_data": {
        "cargo_quantity_mt": 40000,
        "days_alongside": 3.39,
        "arrival_time": "2024-11-15T10:12:00",
        "departure_time": "2024-11-22T13:00:00",
        "activity": "Exporting Iron Ore",
        "num_operations": 2,
        "num_holds": 7,
    },
}


def main():
    parser = argparse.ArgumentParser(description="Validate Durban port dues calculation")
    parser.add_argument("--pdf", required=True, help="Path to Port_Tariff.pdf")
    parser.add_argument("--force", action="store_true", help="Force re-import of PDF")
    parser.add_argument(
        "--tolerance", type=float, default=2.0, help="PASS tolerance %% (default 2)"
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        console.print(f"[red]ERROR: PDF not found: {pdf_path}[/red]")
        sys.exit(1)

    from app.orchestrator import get_orchestrator
    from app.core.validation.validator import (
        validate,
        print_validation_report,
        GROUND_TRUTH_DURBAN,
    )

    orchestrator = get_orchestrator()

    # Step 1: Import PDF
    console.print(f"\n[bold cyan]Step 1: Importing PDF → {pdf_path.name}[/bold cyan]")
    result = orchestrator.import_pdf(pdf_path, force=args.force)
    console.print(
        f"  ✓ doc_id={result['document_id']} | "
        f"pages={result['num_pages']} | chunks={result['num_chunks']} | "
        f"{result['message']}"
    )

    # Step 2: Compute
    console.print("\n[bold cyan]Step 2: Computing Durban dues for SUDESTADA...[/bold cyan]")
    response = orchestrator.ask(
        port="Durban",
        vessel_profile=DEFAULT_VESSEL_PROFILE,
        question="Calculate all dues",
        currency="ZAR",
        include_vat=True,
        debug=True,
    )

    console.print(f"  ✓ Computed {len(response.line_items)} line items")
    if response.warnings:
        console.print(f"  ⚠ Warnings: {len(response.warnings)}")
        for w in response.warnings[:5]:
            console.print(f"    - {w}")

    # Step 3: Validate
    console.print("\n[bold cyan]Step 3: Validation Results[/bold cyan]")
    line_items_raw = [item.model_dump() for item in response.line_items]
    results = validate(line_items_raw, GROUND_TRUTH_DURBAN, args.tolerance)
    print_validation_report(results)

    # Step 4: Detailed breakdown
    console.print("\n[bold cyan]Step 4: Computation Detail[/bold cyan]")
    for item in response.line_items:
        console.print(f"\n[yellow]{item.name}[/yellow]")
        for step in item.formula_steps:
            console.print(f"  {step}")
        if item.citations:
            cit = item.citations[0]
            console.print(
                f"  📖 Citation: Page {cit.page}, §{cit.section}, conf={cit.confidence:.2f}"
            )

    # Exit code
    all_pass = all(r.passed for r in results)
    console.print(
        f"\n{'[green]✅ VALIDATION PASSED[/green]' if all_pass else '[red]❌ VALIDATION FAILED[/red]'}"
    )
    sys.exit(0 if all_pass else 1)


if __name__ == "__main__":
    main()
