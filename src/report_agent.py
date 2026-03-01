"""
Report agent dispatcher — selects the correct agent implementation
based on the ``AGENT_FRAMEWORK`` environment variable.

Provides the same ``ReportAgent(session).run()`` API so callers
(``main.py``, ``utils.py``) don't need to change.

Supported frameworks:
    - ``"openai_sdk"`` → ``agent_openai_sdk.OpenAISDKAgent``
    - ``"langgraph"``  → ``agent_langgraph.LangGraphAgent``

Set ``AGENT_FRAMEWORK`` in ``.env`` to switch.
"""

from __future__ import annotations

import logging
from typing import Any

from src.config import get_config
logger = logging.getLogger(__name__)

class ReportAgent:

    def __init__(self, session: Any):
        self._session = session
        self._cfg = get_config()
        self._agent = self._create_agent()

    def _create_agent(self) -> Any:
        """Import and instantiate the correct agent based on config."""
        framework = self._cfg.framework

        if framework == "openai_sdk":
            from src.agent_openai_sdk import OpenAISDKAgent
            logger.info("Using agent framework: OpenAI SDK")
            return OpenAISDKAgent(self._session)

        elif framework == "langgraph":
            from src.agent_langgraph import LangGraphAgent
            logger.info("Using agent framework: LangGraph")
            return LangGraphAgent(self._session)

        else:
            raise ValueError(f"Unknown AGENT_FRAMEWORK: '{framework}'")

    async def run(self) -> dict:
        """Run the selected agent and return the result dict."""
        return await self._agent.run()
