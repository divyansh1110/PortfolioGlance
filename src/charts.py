from __future__ import annotations

import json
import logging
import os
import tempfile
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

logger = logging.getLogger(__name__)


class ChartGenerator:
    """Generates informative portfolio visualisations as PNG files."""

    # Colour palette 
    COLORS = [
        "#6366f1", 
        "#f59e0b", 
        "#10b981",  
        "#ef4444",  
        "#3b82f6",  
        "#ec4899",  
        "#8b5cf6",  
        "#14b8a6",  
        "#f97316",  
        "#06b6d4",  
    ]

    DARK_BG = "#1e1e2e"
    CARD_BG = "#2a2a3c"
    TEXT_COLOR = "#e2e8f0"
    GRID_COLOR = "#3a3a4c"


    def __init__(self, holdings_json: str, mf_holdings_json: str):
        self.holdings: list[dict] = (
            json.loads(holdings_json) if isinstance(holdings_json, str) else holdings_json
        )
        self.mf_holdings: list[dict] = (
            json.loads(mf_holdings_json) if isinstance(mf_holdings_json, str) else mf_holdings_json
        )
        self._output_dir: str = tempfile.mkdtemp(prefix="portfolioglance_charts_")

    def generate_all(self) -> list[tuple[str, str]]:
        """Generate all portfolio charts and return list of (filepath, description)."""
        logger.info("Generating charts in %s", self._output_dir)
        charts: list[tuple[str, str]] = []

        for method in (
            self.chart_asset_allocation,
            self.chart_top_holdings,
            self.chart_pnl_breakdown,
            self.chart_day_change,
            self.chart_concentration,
        ):
            try:
                charts.append(method())
            except Exception as e:
                logger.warning("Failed to generate %s chart: %s", method.__name__, e)

        logger.info("Generated %d chart(s)", len(charts))
        return charts


    def chart_asset_allocation(self) -> tuple[str, str]:
        """Pie chart: total value in Stocks vs Mutual Funds."""
        stock_value = sum(
            int(h.get("opening_quantity", 0)) * float(h.get("last_price", 0))
            for h in self.holdings
        )
        mf_value = sum(float(m.get("market_value", 0)) for m in self.mf_holdings)

        labels = ["Stocks", "Mutual Funds"]
        values = [stock_value, mf_value]
        total = sum(values) or 1

        fig, ax = plt.subplots(figsize=(7, 5))
        fig.patch.set_facecolor(self.DARK_BG)

        wedges, texts, autotexts = ax.pie(
            values,
            labels=labels,
            autopct=lambda p: f"₹{p * total / 100:,.0f}\n({p:.1f}%)",
            colors=self.COLORS[:2],
            startangle=140,
            textprops={"color": self.TEXT_COLOR, "fontsize": 11},
            wedgeprops={"edgecolor": self.DARK_BG, "linewidth": 2},
            pctdistance=0.55,
        )
        for t in autotexts:
            t.set_fontsize(9)
            t.set_fontweight("bold")

        ax.set_title(
            "Asset Allocation: Stocks vs Mutual Funds",
            fontsize=14, fontweight="bold", color=self.TEXT_COLOR, pad=20,
        )

        path = self._save_fig(fig, "asset_allocation")
        return path, "Asset Allocation – Stocks vs Mutual Funds"


    def chart_top_holdings(self, top_n: int = 10) -> tuple[str, str]:
        """Horizontal bar chart of top holdings by market value."""
        enriched = []
        for h in self.holdings:
            qty = int(h.get("opening_quantity", 0))
            price = float(h.get("last_price", 0))
            enriched.append({"symbol": h.get("tradingsymbol", "?"), "value": qty * price})

        enriched.sort(key=lambda x: x["value"], reverse=True)
        top = enriched[:top_n]

        fig, ax = plt.subplots(figsize=(9, 6))
        self._apply_dark_style(fig, ax)

        symbols = [t["symbol"] for t in reversed(top)]
        values = [t["value"] for t in reversed(top)]

        bars = ax.barh(symbols, values, color=self.COLORS[0], edgecolor=self.CARD_BG, height=0.6)

        for bar, val in zip(bars, values):
            ax.text(
                bar.get_width() + max(values) * 0.01,
                bar.get_y() + bar.get_height() / 2,
                f"₹{val:,.0f}",
                va="center", color=self.TEXT_COLOR, fontsize=9,
            )

        ax.set_xlabel("Market Value (₹)")
        ax.set_title(f"Top {len(top)} Holdings by Market Value", fontsize=14, fontweight="bold", pad=15)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"₹{x:,.0f}"))
        ax.grid(axis="x", color=self.GRID_COLOR, alpha=0.3)

        fig.tight_layout()
        path = self._save_fig(fig, "top_holdings")
        return path, f"Top {len(top)} Holdings by Market Value"


    def chart_pnl_breakdown(self, top_n: int = 15) -> tuple[str, str]:
        """Bar chart showing P&L per stock, coloured green (profit) / red (loss)."""
        enriched = []
        for h in self.holdings:
            pnl = float(h.get("pnl", 0))
            enriched.append({"symbol": h.get("tradingsymbol", "?"), "pnl": pnl})

        enriched.sort(key=lambda x: abs(x["pnl"]), reverse=True)
        top = enriched[:top_n]
        top.sort(key=lambda x: x["pnl"])

        fig, ax = plt.subplots(figsize=(9, 6))
        self._apply_dark_style(fig, ax)

        symbols = [t["symbol"] for t in top]
        pnls = [t["pnl"] for t in top]
        bar_colors = ["#10b981" if p >= 0 else "#ef4444" for p in pnls]

        ax.barh(symbols, pnls, color=bar_colors, edgecolor=self.CARD_BG, height=0.6)

        ax.set_xlabel("Profit / Loss (₹)")
        ax.set_title("P&L Breakdown by Stock", fontsize=14, fontweight="bold", pad=15)
        ax.axvline(0, color=self.GRID_COLOR, linewidth=0.8)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"₹{x:,.0f}"))
        ax.grid(axis="x", color=self.GRID_COLOR, alpha=0.3)

        fig.tight_layout()
        path = self._save_fig(fig, "pnl_breakdown")
        return path, "Profit & Loss Breakdown by Stock"

    def chart_day_change(self) -> tuple[str, str]:
        """Bar chart of day change percentage per stock."""
        data = []
        for h in self.holdings:
            pct = float(h.get("day_change_percentage", 0))
            data.append({"symbol": h.get("tradingsymbol", "?"), "pct": pct})

        data.sort(key=lambda x: x["pct"])

        fig, ax = plt.subplots(figsize=(9, max(4, len(data) * 0.35)))
        self._apply_dark_style(fig, ax)

        symbols = [d["symbol"] for d in data]
        pcts = [d["pct"] for d in data]
        bar_colors = ["#10b981" if p >= 0 else "#ef4444" for p in pcts]

        ax.barh(symbols, pcts, color=bar_colors, edgecolor=self.CARD_BG, height=0.6)

        ax.set_xlabel("Day Change (%)")
        ax.set_title("Today's Performance by Stock", fontsize=14, fontweight="bold", pad=15)
        ax.axvline(0, color=self.GRID_COLOR, linewidth=0.8)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:+.1f}%"))
        ax.grid(axis="x", color=self.GRID_COLOR, alpha=0.3)

        fig.tight_layout()
        path = self._save_fig(fig, "day_change")
        return path, "Today's Performance – Day Change %"

    def chart_concentration(self, top_n: int = 5) -> tuple[str, str]:
        """Donut chart showing portfolio concentration — top N vs rest."""
        enriched = []
        for h in self.holdings:
            qty = int(h.get("opening_quantity", 0))
            price = float(h.get("last_price", 0))
            enriched.append({"symbol": h.get("tradingsymbol", "?"), "value": qty * price})

        enriched.sort(key=lambda x: x["value"], reverse=True)
        total = sum(e["value"] for e in enriched) or 1

        top = enriched[:top_n]
        rest_value = sum(e["value"] for e in enriched[top_n:])

        labels = [t["symbol"] for t in top]
        values = [t["value"] for t in top]
        if rest_value > 0:
            labels.append(f"Others ({len(enriched) - top_n})")
            values.append(rest_value)

        fig, ax = plt.subplots(figsize=(7, 5))
        fig.patch.set_facecolor(self.DARK_BG)

        wedges, texts, autotexts = ax.pie(
            values,
            labels=labels,
            autopct=lambda p: f"{p:.1f}%",
            colors=self.COLORS[: len(values)],
            startangle=140,
            textprops={"color": self.TEXT_COLOR, "fontsize": 10},
            wedgeprops={"edgecolor": self.DARK_BG, "linewidth": 2, "width": 0.45},
            pctdistance=0.78,
        )
        for t in autotexts:
            t.set_fontsize(8)
            t.set_fontweight("bold")

        ax.set_title(
            "Portfolio Concentration",
            fontsize=14, fontweight="bold", color=self.TEXT_COLOR, pad=20,
        )

        path = self._save_fig(fig, "concentration")
        return path, "Portfolio Concentration – Top Holdings"

    def _apply_dark_style(self, fig: plt.Figure, ax: plt.Axes) -> None:
        """Apply consistent dark theme to a figure/axes."""
        fig.patch.set_facecolor(self.DARK_BG)
        ax.set_facecolor(self.CARD_BG)
        ax.tick_params(colors=self.TEXT_COLOR, which="both")
        ax.xaxis.label.set_color(self.TEXT_COLOR)
        ax.yaxis.label.set_color(self.TEXT_COLOR)
        ax.title.set_color(self.TEXT_COLOR)
        for spine in ax.spines.values():
            spine.set_color(self.GRID_COLOR)

    def _save_fig(self, fig: plt.Figure, name: str) -> str:
        """Save figure and return the path."""
        path = os.path.join(self._output_dir, f"{name}.png")
        fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        logger.info("  📊 Chart saved: %s", path)
        return path
