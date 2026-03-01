import json
import logging
import os

import pyfiglet

logger = logging.getLogger(__name__)


class PortfolioUtils:
    """Collection of static utility methods for the application."""

    @staticmethod
    def create_styled_banner() -> None:
        """Create and print a styled banner for Portfolio Glance."""
        word1 = pyfiglet.figlet_format("PORTFOLIO", font="ansi_shadow")
        word2 = pyfiglet.figlet_format("GLANCE", font="ansi_shadow")

        full_text = (word1 + word2).splitlines()

        width = 75
        print(f"  ╔{'═' * (width - 2)}╗")
        print(f"  ║{' ' * (width - 2)}║")

        for line in full_text:
            centered_line = line.center(width - 2)
            print(f"  ║{centered_line}║")

        print(f"  ║{' ' * (width - 2)}║")
        print(f"  ║{'Portfolio Glance v1.0.0'.center(width - 2)}║")
        print(f"  ║{'Self-Directed Trading Platform'.center(width - 2)}║")
        print(f"  ║{' ' * (width - 2)}║")
        print(f"  ╚{'═' * (width - 2)}╝")


    @staticmethod
    def clear_terminal() -> None:
        """Clear the terminal screen."""
        os.system("cls" if os.name == "nt" else "clear")

    @staticmethod
    async def generate_report(session) -> None:
        """Generate portfolio report using the LangGraph multi-LLM agent and send it via email."""
        from .report_agent import ReportAgent

        logger.info("Starting LangGraph report agent")
        agent = ReportAgent(session)
        result = await agent.run()
        if result.get("error"):
            logger.error("Report agent encountered an error: %s", result["error"])
        else:
            logger.info("Report generated and sent successfully")

    @staticmethod
    def format_holdings(holdings_json: str) -> str:
        """Format equity holdings into a clean JSON summary.

        Accepts either a JSON string or a list of holding dicts.
        Returns a JSON string with per-stock details and portfolio totals.
        """
        try:
            if isinstance(holdings_json, str):
                holdings = json.loads(holdings_json)
            else:
                holdings = holdings_json
        except (json.JSONDecodeError, TypeError):
            return str(holdings_json)

        formatted = []
        total_value = 0
        total_pnl = 0

        for h in holdings:
            qty = int(h.get("opening_quantity", 0))
            avg = float(h.get("average_price", 0))
            ltp = float(h.get("last_price", 0))
            pnl = float(h.get("pnl", 0))
            mv = qty * ltp
            day_chg = float(h.get("day_change_percentage", 0))
            total_value += mv
            total_pnl += pnl

            formatted.append({
                "symbol": h.get("tradingsymbol", "?"),
                "exchange": h.get("exchange", "NSE"),
                "qty": qty,
                "avg_cost": round(avg, 2),
                "current_price": round(ltp, 2),
                "market_value": round(mv, 2),
                "pnl": round(pnl, 2),
                "pnl_pct": round((pnl / (qty * avg) * 100) if qty * avg else 0, 2),
                "day_change_pct": round(day_chg, 2),
            })

        return json.dumps({
            "total_equity_value": round(total_value, 2),
            "total_equity_pnl": round(total_pnl, 2),
            "num_stocks": len(formatted),
            "holdings": formatted,
        }, indent=2)

    @staticmethod
    def format_mf_holdings(mf_json: str) -> str:
        """Format mutual-fund holdings into a clean JSON summary.

        Accepts either a JSON string or a list of MF holding dicts.
        Returns a JSON string with per-fund details and portfolio totals.
        """
        try:
            mf = json.loads(mf_json) if isinstance(mf_json, str) else mf_json
        except (json.JSONDecodeError, TypeError):
            return str(mf_json)

        formatted = []
        total_inv = 0
        total_cur = 0

        for m in mf:
            qty = float(m.get("quantity", 0))
            avg = float(m.get("average_price", 0))
            ltp = float(m.get("last_price", 0))
            invested = qty * avg
            current = qty * ltp
            pnl = current - invested
            total_inv += invested
            total_cur += current

            formatted.append({
                "fund": m.get("fund", m.get("tradingsymbol", "?")),
                "folio": m.get("folio", ""),
                "units": round(qty, 4),
                "avg_nav": round(avg, 2),
                "current_nav": round(ltp, 2),
                "invested": round(invested, 2),
                "current_value": round(current, 2),
                "pnl": round(pnl, 2),
                "returns_pct": round((pnl / invested * 100) if invested else 0, 2),
            })

        return json.dumps({
            "total_mf_invested": round(total_inv, 2),
            "total_mf_current": round(total_cur, 2),
            "total_mf_pnl": round(total_cur - total_inv, 2),
            "num_funds": len(formatted),
            "holdings": formatted,
        }, indent=2)
