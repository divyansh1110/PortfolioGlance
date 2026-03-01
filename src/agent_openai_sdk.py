from __future__ import annotations

import json
import logging
from typing import Any

from openai import AsyncOpenAI
from tavily import TavilyClient

from src.config import get_config, ProviderConfig
from src.utils import PortfolioUtils
from src.prompts import (
    SYSTEM_PROMPT,
    VERIFICATION_PROMPT,
    SYNTHESIS_PROMPT,
    build_analysis_message,
    build_verification_message,
    build_synthesis_message,
)

logger = logging.getLogger(__name__)


class OpenAISDKAgent:
    """Multi-LLM report agent using the raw OpenAI SDK."""

    def __init__(self, session: Any):
        self._session = session
        self._cfg = get_config()

        self._primary_client = self._make_client(self._cfg.primary)
        self._verification_client = self._make_client(self._cfg.verification)
        self._synthesis_client = self._make_client(self._cfg.synthesis)

        self._tavily_client: TavilyClient | None = None
        if self._cfg.tavily_api_key:
            self._tavily_client = TavilyClient(api_key=self._cfg.tavily_api_key)

    # Public entry point
    async def run(self) -> dict:
        """Execute the full report-generation pipeline."""
        logger.info("═══ Starting OpenAI SDK Report Agent ═══")
        logger.info("  Primary:      %s / %s", self._cfg.primary.name, self._cfg.primary.model)
        logger.info("  Verification: %s / %s", self._cfg.verification.name, self._cfg.verification.model)
        logger.info("  Synthesis:    %s / %s", self._cfg.synthesis.name, self._cfg.synthesis.model)

        result: dict[str, Any] = {}
        try:
            result = await self._fetch_data()

            draft = await self._primary_analysis(result)
            result["draft_report"] = draft

            feedback = await self._verification(result)
            result["verification_feedback"] = feedback

            final = await self._synthesize(result)
            result["final_report"] = final

            email_result = await self._send_email(result)
            if "error" in email_result:
                result["error"] = email_result["error"]

            logger.info("═══ OpenAI SDK Report Agent completed ═══")
        except Exception as e:
            logger.exception("OpenAI SDK agent error")
            result["error"] = str(e)

        return result

    # Pipeline steps
    async def _fetch_data(self) -> dict:
        """Fetch portfolio data from Kite MCP."""
        logger.info("▶ Step 1/5: Fetching portfolio data")

        userinfo = await self._session.call_tool("get_profile")
        holdings = await self._session.call_tool("get_holdings")
        mf_holdings = await self._session.call_tool("get_mf_holdings")

        if isinstance(userinfo, str):
            try:
                userinfo = json.loads(userinfo)
            except (json.JSONDecodeError, TypeError):
                userinfo = {"raw": userinfo}

        logger.info("  ✔ Data fetched for %s", userinfo.get("user_name", "unknown"))
        return {
            "userinfo": userinfo,
            "holdings_json": holdings,
            "mf_holdings_json": mf_holdings,
        }

    async def _primary_analysis(self, state: dict) -> str:
        """Run the primary LLM analysis with tool-use (ReAct loop)."""
        logger.info("▶ Step 2/5: Primary analysis (%s / %s)",
                     self._cfg.primary.name, self._cfg.primary.model)

        tools = await self._build_tool_definitions()

        # Build structured holdings data for the prompt
        holdings_data = PortfolioUtils.format_holdings(state["holdings_json"])
        mf_data = PortfolioUtils.format_mf_holdings(state["mf_holdings_json"])

        user_msg = build_analysis_message(
            investor_name=state["userinfo"].get("user_name", "Investor"),
            holdings_data=holdings_data,
            mf_holdings_data=mf_data,
        )

        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ]

        return await self._react_loop(
            client=self._primary_client,
            model=self._cfg.primary.model,
            messages=messages,
            tools=tools,
            step_name="primary_analysis",
        )

    async def _verification(self, state: dict) -> str:
        """Run the verification LLM with tool-use (ReAct loop)."""
        logger.info("▶ Step 3/5: Verification (%s / %s)",
                     self._cfg.verification.name, self._cfg.verification.model)

        tools = await self._build_tool_definitions()

        user_msg = build_verification_message(
            draft_report=state["draft_report"],
            holdings_data=state["holdings_json"][:self._cfg.tool_output_limit],
            mf_holdings_data=state["mf_holdings_json"][:self._cfg.tool_output_limit],
        )

        messages: list[dict] = [
            {"role": "system", "content": VERIFICATION_PROMPT},
            {"role": "user", "content": user_msg},
        ]

        return await self._react_loop(
            client=self._verification_client,
            model=self._cfg.verification.model,
            messages=messages,
            tools=tools,
            step_name="verification",
        )

    async def _synthesize(self, state: dict) -> str:
        """Merge draft + verification into the final report (no tools)."""
        logger.info("▶ Step 4/5: Synthesis (%s / %s)",
                     self._cfg.synthesis.name, self._cfg.synthesis.model)

        user_msg = build_synthesis_message(
            draft_report=state["draft_report"],
            verification_feedback=state["verification_feedback"],
        )

        messages: list[dict] = [
            {"role": "system", "content": SYNTHESIS_PROMPT},
            {"role": "user", "content": user_msg},
        ]

        response = await self._synthesis_client.chat.completions.create(
            model=self._cfg.synthesis.model,
            messages=messages,
            temperature=self._cfg.temperature,
        )

        report = response.choices[0].message.content or "Error: empty synthesis response"
        logger.info("  ✔ Final report synthesised (%d chars)", len(report))
        return report

    async def _send_email(self, state: dict) -> dict:
        """Generate charts and email the final report."""
        logger.info("▶ Step 5/5: Sending email with charts")
        from src.mailer import Mailer
        from src.charts import ChartGenerator

        email = state["userinfo"].get("email")
        if not email:
            logger.error("  ✘ No email in user profile")
            return {"error": "No email address in user profile"}

        charts: list = []
        try:
            generator = ChartGenerator(
                state["holdings_json"],
                state["mf_holdings_json"],
            )
            charts = generator.generate_all()
            logger.info("  📊 Generated %d chart(s)", len(charts))
        except Exception as e:
            logger.warning("  ⚠ Chart generation failed: %s", e)

        try:
            mailer = Mailer()
            mailer.send(email, state["final_report"], image_attachments=charts or None)
            logger.info("  ✔ Report emailed to %s with %d chart(s)", email, len(charts))
        except Exception as e:
            logger.exception("  ✘ Email failed")
            return {"error": str(e)}

        return {}

 
    # ReAct loop
    async def _react_loop(
        self,
        client: AsyncOpenAI,
        model: str,
        messages: list[dict],
        tools: list[dict],
        step_name: str,
    ) -> str:
        """Run a ReAct (Reason + Act) loop until the model responds without tool calls."""
        max_iter = self._cfg.max_tool_iterations

        for iteration in range(1, max_iter + 1):
            try:
                response = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=tools if tools else None,
                    tool_choice="auto" if tools else None,
                    temperature=self._cfg.temperature,
                )
            except Exception as e:
                logger.error("  ✘ LLM call failed at iteration %d: %s", iteration, e)
                return f"Error: LLM call failed — {e}"

            choice = response.choices[0]
            assistant_msg = choice.message

            if not assistant_msg.tool_calls:
                content = assistant_msg.content or ""
                if content:
                    logger.info("  ✔ %s completed after %d iteration(s) (%d chars)",
                                step_name, iteration, len(content))
                    return content
                logger.warning("  ⚠ Empty response at iteration %d, retrying", iteration)
                continue

            tool_calls_serialized = []
            for tc in assistant_msg.tool_calls:
                tool_calls_serialized.append({
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                })

            messages.append({
                "role": "assistant",
                "content": assistant_msg.content or None,
                "tool_calls": tool_calls_serialized,
            })

            # Execute each tool call
            tool_results = await self._execute_tool_calls(assistant_msg.tool_calls)
            messages.extend(tool_results)

            logger.info("  ↻ %s iteration %d: %d tool call(s)",
                        step_name, iteration, len(assistant_msg.tool_calls))

        logger.warning("  ⚠ %s hit max iterations (%d)", step_name, max_iter)
        last_content = messages[-1].get("content", "") if messages else ""
        return last_content or f"Error: {step_name} reached max {max_iter} iterations"

    async def _build_tool_definitions(self) -> list[dict]:
        """Build OpenAI-format tool definitions from Kite MCP + web search."""
        tools = []

        # Kite MCP tools
        mcp_tools = await self._session.list_tools()
        for t in mcp_tools:
            schema = getattr(t, "inputSchema", None) or {}
            tools.append({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": getattr(t, "description", "") or t.name,
                    "parameters": schema,
                },
            })

        # Web search tool
        tools.append({
            "type": "function",
            "function": {
                "name": "web_search",
                "description": (
                    "Search the web for latest market news, stock analysis, "
                    "mutual fund reviews, and financial data. Use this to verify "
                    "prices, find recent events, and enrich the portfolio analysis."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Search query — be specific, e.g. 'RELIANCE Industries Q3 2025 results' or 'HDFC Bank stock outlook March 2025'",
                        }
                    },
                    "required": ["query"],
                },
            },
        })

        logger.info("  Built %d tool definitions (%d MCP + 1 web_search)",
                     len(tools), len(tools) - 1)
        return tools

    async def _execute_tool_calls(self, tool_calls: list) -> list[dict]:
        """Execute tool calls and return message-format results."""
        results = []
        limit = self._cfg.tool_output_limit

        for tc in tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments)
            except json.JSONDecodeError:
                args = {}

            logger.debug("  🔧 Executing: %s(%s)", name, json.dumps(args)[:200])

            try:
                if name == "web_search":
                    output = self._execute_web_search(args)
                else:
                    raw = await self._session.call_tool(name, args)
                    output = json.dumps(raw, default=str) if isinstance(raw, (dict, list)) else str(raw)
            except Exception as e:
                logger.error("  ✘ Tool %s failed: %s", name, e)
                output = f"Error executing {name}: {e}"

            results.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": output[:limit],
            })

        return results

    def _execute_web_search(self, args: dict) -> str:
        """Execute web search via Tavily API."""
        query = args.get("query", "")
        if not query:
            return "Error: empty search query"

        if not self._tavily_client:
            return "Error: TAVILY_API_KEY not configured — web search unavailable"

        try:
            response = self._tavily_client.search(
                query=query,
                search_depth="advanced",
                max_results=self._cfg.max_web_results,
            )
            parts = []
            for result in response.get("results", []):
                title = result.get("title", "")
                content = result.get("content", "")
                url = result.get("url", "")
                parts.append(f"**{title}**\n{content}\nSource: {url}")
            return "\n\n---\n\n".join(parts) if parts else "No results found."
        except Exception as e:
            logger.error("  ✘ Web search failed: %s", e)
            return f"Web search error: {e}"

    @staticmethod
    def _make_client(provider: ProviderConfig) -> AsyncOpenAI:
        """Create an AsyncOpenAI client for the given provider."""
        return AsyncOpenAI(
            api_key=provider.api_key,
            base_url=provider.base_url,
        )
