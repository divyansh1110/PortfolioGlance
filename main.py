from dotenv import load_dotenv
from InquirerPy import prompt
import asyncio
import logging

load_dotenv()

from src.logging_config import LoggingConfig
from src.utils import PortfolioUtils
from src.KiteMcp import get_kite_session, KiteMcpSession
from src.display import AllHoldingsDisplay

LoggingConfig.setup()
logger = logging.getLogger(__name__)


class PortfolioGlanceApp:
    """Main application class for Portfolio Glance."""

    CHOICES = [
        "Generate Report",
        "Display Holdings",
        "Exit",
    ]

    def __init__(self):
        logger.info("Welcome to Portfolio Glance - Your Self-Directed Trading Platform!")
        PortfolioUtils.create_styled_banner()

    async def run(self) -> None:
        """Main application loop — connect to Kite and present the interactive menu."""
        async with get_kite_session() as session:
            login_url = await session.login()
            print(f"\n🔗 Login here: {login_url}\n")
            input("Press ENTER after you have completed the login in your browser...")

            while True:
                print("Please choose an option to proceed:\n")
                questions = [
                    {
                        "type": "list",
                        "name": "choice",
                        "message": "What do you want to do?",
                        "choices": self.CHOICES,
                    }
                ]

                result = await asyncio.to_thread(prompt, questions=questions)
                result = result["choice"]
                choice_index = self.CHOICES.index(result)

                if choice_index == 0:
                    await self._generate_report(session)
                elif choice_index == 1:
                    await self._display_all_holdings(session)
                elif choice_index == 2:
                    logger.info("Exiting Portfolio Glance")
                    return

                input("\nPress ENTER to continue to the main menu...")
                PortfolioUtils.clear_terminal()

    async def _generate_report(self, session: KiteMcpSession) -> None:
        logger.info("Generating report... Please wait.")
        await PortfolioUtils.generate_report(session)
        logger.info("Report generation complete.")

    async def _display_all_holdings(self, session: KiteMcpSession) -> None:
        logger.info("Fetching all holdings")
        holdings = await session.call_tool("get_holdings")
        mf_holdings = await session.call_tool("get_mf_holdings")
        print()
        AllHoldingsDisplay(holdings, mf_holdings).display()


if __name__ == "__main__":
    asyncio.run(PortfolioGlanceApp().run())