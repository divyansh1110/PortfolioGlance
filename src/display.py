import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

logger = logging.getLogger(__name__)


def _colour_value(value: float, fmt: str = ",.2f", suffix: str = "") -> Text:
    """Return a Rich Text with green/red colour based on sign."""
    formatted = f"{value:{fmt}}{suffix}"
    if value > 0:
        return Text(f"▲ {formatted}", style="bold green")
    elif value < 0:
        return Text(f"▼ {formatted}", style="bold red")
    return Text(formatted, style="dim")


class BaseDisplay(ABC):
    """Abstract base for all display types."""

    title: str = ""
    header_style: str = "bold magenta"
    total_style: str = "bold cyan"

    def __init__(self, raw_json: str | list | dict):
        self._raw = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
        self._rows: list[dict[str, Any]] = []
        self._total_row: dict[str, Any] | None = None

    @abstractmethod
    def _extract_rows(self) -> list[dict[str, Any]]:
        """Return list of dicts with the columns to display."""
        ...

    @abstractmethod
    def _build_total_row(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Return a single dict representing the TOTAL row."""
        ...

    def display(self) -> None:
        """Parse, compute totals, and print the table."""
        self._rows = self._extract_rows()
        if not self._rows:
            logger.warning("No data to display for %s", self.__class__.__name__)
            return
        self._total_row = self._build_total_row(self._rows)
        self._print_table()

    def _print_table(self) -> None:
        console = Console()
        table = Table(
            title=self.title,
            show_header=True,
            header_style=self.header_style,
            show_lines=True,
            padding=(0, 1),
        )

        columns = list(self._rows[0].keys())
        for col in columns:
            justify = "left" if col in ("tradingsymbol", "fund", "exchange", "folio") else "right"
            table.add_column(col, justify=justify)

        for row in self._rows:
            table.add_row(*[
                v if isinstance(v, Text) else Text(str(v))
                for v in (row[c] for c in columns)
            ])

        # Styled total row
        if self._total_row:
            table.add_row(
                *[
                    v if isinstance(v, Text) else Text(str(v), style=self.total_style)
                    for v in (self._total_row.get(c, "") for c in columns)
                ],
                style=self.total_style,
            )

        console.print(table)


# ======================================================================
# Equity Holdings
# ======================================================================
class HoldingsDisplay(BaseDisplay):
    """Display equity (stock) holdings with enriched columns."""

    title = "📈 Equity Holdings"

    def _extract_rows(self) -> list[dict[str, Any]]:
        # Pre-compute total market value for weight %
        total_mv = sum(
            int(h.get("opening_quantity", 0)) * float(h.get("last_price", 0))
            for h in self._raw
        )

        rows: list[dict[str, Any]] = []
        for item in self._raw:
            qty = int(item.get("opening_quantity", 0))
            avg = float(item.get("average_price", 0))
            last = float(item.get("last_price", 0))
            invested = qty * avg
            market_val = qty * last
            pnl = float(item.get("pnl", 0))
            pnl_pct = (pnl / invested * 100) if invested else 0.0
            day_chg = float(item.get("day_change", 0)) * qty
            day_chg_pct = float(item.get("day_change_percentage", 0))
            weight = (market_val / total_mv * 100) if total_mv else 0.0

            rows.append({
                "Symbol": item.get("tradingsymbol", ""),
                "Exch": item.get("exchange", ""),
                "Qty": qty,
                "Avg Price": f"{avg:.2f}",
                "LTP": f"{last:.2f}",
                "Invested": f"{invested:,.2f}",
                "Mkt Value": f"{market_val:,.2f}",
                "P&L": _colour_value(pnl),
                "P&L %": _colour_value(pnl_pct, fmt=".2f", suffix="%"),
                "Day Chg": _colour_value(day_chg),
                "Day Chg %": _colour_value(day_chg_pct, fmt=".2f", suffix="%"),
                "Weight %": f"{weight:.1f}%",
            })
        return rows

    def _build_total_row(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        raw = self._raw
        total_qty = sum(int(h.get("opening_quantity", 0)) for h in raw)
        total_invested = sum(
            int(h.get("opening_quantity", 0)) * float(h.get("average_price", 0))
            for h in raw
        )
        total_mv = sum(
            int(h.get("opening_quantity", 0)) * float(h.get("last_price", 0))
            for h in raw
        )
        total_pnl = sum(float(h.get("pnl", 0)) for h in raw)
        total_pnl_pct = (total_pnl / total_invested * 100) if total_invested else 0.0
        total_day_change = sum(
            float(h.get("day_change", 0)) * int(h.get("opening_quantity", 0))
            for h in raw
        )

        return {
            "Symbol": "TOTAL",
            "Exch": "",
            "Qty": total_qty,
            "Avg Price": "",
            "LTP": "",
            "Invested": f"{total_invested:,.2f}",
            "Mkt Value": f"{total_mv:,.2f}",
            "P&L": _colour_value(total_pnl),
            "P&L %": _colour_value(total_pnl_pct, fmt=".2f", suffix="%"),
            "Day Chg": _colour_value(total_day_change),
            "Day Chg %": "",
            "Weight %": "100%",
        }


# ======================================================================
# Mutual-Fund Holdings (with manually calculated PnL)
# ======================================================================
class MFHoldingsDisplay(BaseDisplay):
    """Display mutual-fund holdings with manually computed PnL."""

    title = "💰 Mutual Fund Holdings"

    def _extract_rows(self) -> list[dict[str, Any]]:
        # Pre-compute total current value for weight %
        total_cv = sum(
            float(h.get("quantity", 0)) * float(h.get("last_price", 0))
            for h in self._raw
        )

        rows: list[dict[str, Any]] = []
        for item in self._raw:
            qty = float(item.get("quantity", 0))
            avg = float(item.get("average_price", 0))
            last = float(item.get("last_price", 0))
            invested = qty * avg
            current_value = qty * last
            pnl = current_value - invested
            returns_pct = (pnl / invested * 100) if invested else 0.0
            weight = (current_value / total_cv * 100) if total_cv else 0.0

            rows.append({
                "Fund": item.get("fund", item.get("tradingsymbol", "")),
                "Folio": item.get("folio", ""),
                "Units": f"{qty:.4f}",
                "Avg NAV": f"{avg:.2f}",
                "Curr NAV": f"{last:.2f}",
                "Invested": f"{invested:,.2f}",
                "Curr Value": f"{current_value:,.2f}",
                "P&L": _colour_value(pnl),
                "Returns %": _colour_value(returns_pct, fmt=".2f", suffix="%"),
                "Weight %": f"{weight:.1f}%",
            })
        return rows

    def _build_total_row(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        raw = self._raw
        total_invested = sum(
            float(h.get("quantity", 0)) * float(h.get("average_price", 0))
            for h in raw
        )
        total_current = sum(
            float(h.get("quantity", 0)) * float(h.get("last_price", 0))
            for h in raw
        )
        total_pnl = total_current - total_invested
        total_returns = (total_pnl / total_invested * 100) if total_invested else 0.0
        return {
            "Fund": "TOTAL",
            "Folio": "",
            "Units": "",
            "Avg NAV": "",
            "Curr NAV": "",
            "Invested": f"{total_invested:,.2f}",
            "Curr Value": f"{total_current:,.2f}",
            "P&L": _colour_value(total_pnl),
            "Returns %": _colour_value(total_returns, fmt=".2f", suffix="%"),
            "Weight %": "100%",
        }



# ======================================================================
# All Holdings (Equity + MF combined)
# ======================================================================
class AllHoldingsDisplay:
    """
    Renders both equity and MF holdings tables sequentially,
    followed by a grand-total summary.
    """

    def __init__(self, holdings_json: str, mf_holdings_json: str):
        self._holdings_json = holdings_json
        self._mf_json = mf_holdings_json

    def display(self) -> None:
        eq = HoldingsDisplay(self._holdings_json)
        mf = MFHoldingsDisplay(self._mf_json)

        eq.display()
        print() 
        mf.display()
        print() 

    
        self._print_grand_total(eq, mf)

    def _print_grand_total(
        self, eq: HoldingsDisplay, mf: MFHoldingsDisplay
    ) -> None:
        """Print a compact grand-total table combining equity + MF totals."""
        eq_invested = self._safe_float(eq._total_row, "Invested")
        eq_mv = self._safe_float(eq._total_row, "Mkt Value")
        eq_pnl = eq_mv - eq_invested

        mf_invested = self._safe_float(mf._total_row, "Invested")
        mf_cv = self._safe_float(mf._total_row, "Curr Value")
        mf_pnl = mf_cv - mf_invested

        grand_invested = eq_invested + mf_invested
        grand_value = eq_mv + mf_cv
        grand_pnl = eq_pnl + mf_pnl
        grand_pnl_pct = (grand_pnl / grand_invested * 100) if grand_invested else 0.0

        eq_pnl_pct = (eq_pnl / eq_invested * 100) if eq_invested else 0.0
        mf_pnl_pct = (mf_pnl / mf_invested * 100) if mf_invested else 0.0

        eq_alloc = (eq_mv / grand_value * 100) if grand_value else 0.0
        mf_alloc = (mf_cv / grand_value * 100) if grand_value else 0.0

        console = Console()
        table = Table(
            title="🏦 Portfolio Grand Total",
            show_header=True,
            header_style="bold magenta",
            show_lines=True,
            padding=(0, 1),
        )
        table.add_column("Category", justify="left")
        table.add_column("Invested", justify="right")
        table.add_column("Current Value", justify="right")
        table.add_column("P&L", justify="right")
        table.add_column("P&L %", justify="right")
        table.add_column("Allocation %", justify="right")

        table.add_row(
            "Equity",
            f"{eq_invested:,.2f}",
            f"{eq_mv:,.2f}",
            _colour_value(eq_pnl),
            _colour_value(eq_pnl_pct, fmt=".2f", suffix="%"),
            f"{eq_alloc:.1f}%",
        )
        table.add_row(
            "Mutual Funds",
            f"{mf_invested:,.2f}",
            f"{mf_cv:,.2f}",
            _colour_value(mf_pnl),
            _colour_value(mf_pnl_pct, fmt=".2f", suffix="%"),
            f"{mf_alloc:.1f}%",
        )
        table.add_row(
            "GRAND TOTAL",
            f"{grand_invested:,.2f}",
            f"{grand_value:,.2f}",
            _colour_value(grand_pnl),
            _colour_value(grand_pnl_pct, fmt=".2f", suffix="%"),
            "100%",
            style="bold cyan",
        )
        console.print(table)

    @staticmethod
    def _safe_float(row: dict | None, key: str) -> float:
        if not row:
            return 0.0
        val = row.get(key, 0)
        if isinstance(val, Text):
            val = val.plain
        try:
            return float(str(val).replace(",", "").replace("▲", "").replace("▼", "").replace("%", "").strip())
        except (ValueError, TypeError):
            return 0.0
