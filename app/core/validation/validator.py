"""
Validation module: compares computed dues against ground truth targets.
Produces PASS/FAIL summary with Fix Plan guidance when failures occur.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from loguru import logger
from rich.console import Console
from rich.table import Table
from rich import box


GROUND_TRUTH_DURBAN = {
    "Light Dues": 60062.04,
    "Port Dues": 199549.22,
    "Towage Dues": 147074.38,
    "VTS Dues": 33315.75,
    "Pilotage Dues": 47189.94,
    "Running Lines Dues": 19639.50,
}

TOLERANCE_PCT = 2.0  # ±2% is PASS


@dataclass
class ValidationResult:
    name: str
    computed: Optional[float]
    target: float
    delta_abs: Optional[float]
    delta_pct: Optional[float]
    passed: bool
    fix_hints: List[str]


def validate(
    line_items: List,
    ground_truth: Dict[str, float] = GROUND_TRUTH_DURBAN,
    tolerance_pct: float = TOLERANCE_PCT,
) -> List[ValidationResult]:
    """Compare computed line items against ground truth."""
    results = []

    for name, target in ground_truth.items():
        # Find matching line item
        computed = None
        for item in line_items:
            # Handle both dict and LineItem objects
            item_name = item.get("name", "") if isinstance(item, dict) else getattr(item, "name", "")
            if item_name.lower() == name.lower():
                computed = item.get("amount") if isinstance(item, dict) else getattr(item, "amount", None)
                break

        if computed is None:
            results.append(
                ValidationResult(
                    name=name,
                    computed=None,
                    target=target,
                    delta_abs=None,
                    delta_pct=None,
                    passed=False,
                    fix_hints=[f"'{name}' was not computed (amount=null). Check retrieval and rule extraction."],
                )
            )
            continue

        delta_abs = computed - target
        delta_pct = (delta_abs / target) * 100

        passed = abs(delta_pct) <= tolerance_pct

        fix_hints = []
        if not passed:
            fix_hints = _generate_fix_hints(name, computed, target, delta_pct)

        results.append(
            ValidationResult(
                name=name,
                computed=computed,
                target=target,
                delta_abs=delta_abs,
                delta_pct=delta_pct,
                passed=passed,
                fix_hints=fix_hints,
            )
        )

    return results


def _generate_fix_hints(
    name: str, computed: float, target: float, delta_pct: float
) -> List[str]:
    """Generate actionable fix hints based on the deviation."""
    hints = []
    over = delta_pct > 0

    if name == "Light Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) Rate should be R117.08 per 100 GT. "
            "(2) Ensure billing_unit='per_100_tons' not 'per_gt'. "
            "(3) Verify ceil() rounding is used."
        )

    elif name == "Port Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) Basic fee = R192.73 per 100 GT. "
            "(2) Incremental = R57.79 per 100 GT per 24h. "
            "(3) Verify exact days in port from arrival→departure timestamps. "
            "(4) Confirm no 35% reduction for cargo-working vessel."
        )

    elif name == "VTS Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) Durban rate = R0.65 per GT (not per 100 GT). "
            "(2) Minimum fee R235.52. "
            "(3) Rate is per-individual-GT (51300 × 0.65 = 33345 before VAT)."
        )

    elif name == "Towage Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) GT=51300 falls in 50001-100000 band at Durban. "
            "(2) Base for band = R73118.07, then R32.24 per 100 GT above 50000. "
            "(3) Number of operations should be 2. "
            "(4) Check port is matched to Durban rate column."
        )

    elif name == "Pilotage Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) Durban basic fee = R18,608.61. "
            "(2) Durban per 100 tons = R9.72. "
            "(3) Number of services = 2 (enter + depart). "
            "(4) Confirm ceil rounding: ⌈51300/100⌉ = 513."
        )

    elif name == "Running Lines Dues":
        hints.append(
            f"{'OVER' if over else 'UNDER'} by {abs(delta_pct):.1f}%. "
            "Check: (1) Durban falls under 'Other Ports' = R1,654.56 per service. "
            "(2) Number of services = 2. "
            "(3) Verify port mapping: Durban → 'Other Ports' category."
        )

    hints.append(
        "General: Re-run /import with force=true to refresh index, then re-check extracted_rule_json."
    )
    return hints


def print_validation_report(results: List[ValidationResult]) -> None:
    """Print rich PASS/FAIL table to console."""
    console = Console()

    table = Table(
        title="🚢 Port Dues Validation Report — Durban (SUDESTADA)",
        box=box.DOUBLE_EDGE,
        show_lines=True,
    )
    table.add_column("Due Type", style="bold cyan")
    table.add_column("Computed (ZAR)", justify="right")
    table.add_column("Target (ZAR)", justify="right")
    table.add_column("Δ Abs", justify="right")
    table.add_column("Δ %", justify="right")
    table.add_column("Status", justify="center")

    all_pass = True
    for r in results:
        status = "[green]✅ PASS[/green]" if r.passed else "[red]❌ FAIL[/red]"
        if not r.passed:
            all_pass = False
        computed_str = f"{r.computed:,.2f}" if r.computed is not None else "NULL"
        delta_abs_str = f"{r.delta_abs:+,.2f}" if r.delta_abs is not None else "N/A"
        delta_pct_str = f"{r.delta_pct:+.2f}%" if r.delta_pct is not None else "N/A"

        table.add_row(
            r.name, computed_str, f"{r.target:,.2f}", delta_abs_str, delta_pct_str, status
        )

    console.print(table)

    if all_pass:
        console.print("\n[bold green]ALL CHECKS PASSED ✅[/bold green]")
    else:
        console.print("\n[bold red]SOME CHECKS FAILED ❌[/bold red]")
        console.print("\n[bold yellow]Fix Plan:[/bold yellow]")
        for r in results:
            if not r.passed:
                console.print(f"\n[cyan]{r.name}:[/cyan]")
                for hint in r.fix_hints:
                    console.print(f"  → {hint}")


def validation_results_to_dict(results: List[ValidationResult]) -> List[dict]:
    """Serialise validation results for API/JSON response."""
    return [
        {
            "name": r.name,
            "computed": r.computed,
            "target": r.target,
            "delta_abs": r.delta_abs,
            "delta_pct": r.delta_pct,
            "passed": r.passed,
            "fix_hints": r.fix_hints,
        }
        for r in results
    ]
