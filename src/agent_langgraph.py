from __future__ import annotations

import json
import logging
from typing import Any, TypedDict

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import StateGraph, END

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


class ReportState(TypedDict, total=False):
    """State that flows through the LangGraph pipeline."""
    session: Any
    userinfo: dict
    holdings_json: str
    mf_holdings_json: str
    holdings_formatted: str
    mf_formatted: str
    draft_report: str
    verification_feedback: str
    final_report: str
    error: str


class LangGraphAgent:
    """Multi-LLM report agent using LangGraph StateGraph.

    Usage::

        agent = LangGraphAgent(session)
        result = await agent.run()
    """

    def __init__(self, session: Any):
        self._session = session
        self._cfg = get_config()
        self._tools: list[StructuredTool] = []
        self._tool_map: dict[str, StructuredTool] = {}

        # Build LLM clients
        self._primary_llm = self._make_llm(self._cfg.primary)
        self._verification_llm = self._make_llm(self._cfg.verification)
        self._synthesis_llm = self._make_llm(self._cfg.synthesis)

        # Tavily client for web search
        self._tavily_client: TavilyClient | None = None
        if self._cfg.tavily_api_key:
            self._tavily_client = TavilyClient(api_key=self._cfg.tavily_api_key)

    # Public entry point
    async def run(self) -> dict:
        """Build and execute the LangGraph pipeline."""
        logger.info("═══ Starting LangGraph Report Agent ═══")
        logger.info("  Primary:      %s / %s", self._cfg.primary.name, self._cfg.primary.model)
        logger.info("  Verification: %s / %s", self._cfg.verification.name, self._cfg.verification.model)
        logger.info("  Synthesis:    %s / %s", self._cfg.synthesis.name, self._cfg.synthesis.model)

        # Pre-build tools (needs async MCP call)
        await self._build_tools()

        # Build graph
        graph = self._build_graph()
        app = graph.compile()

        # Run
        initial_state: ReportState = {"session": self._session}

        try:
            final_state = await app.ainvoke(initial_state)
            logger.info("═══ LangGraph Report Agent completed ═══")
            return dict(final_state)
        except Exception as e:
            logger.exception("LangGraph agent error")
            return {"error": str(e)}

    # Graph construction
    def _build_graph(self) -> StateGraph:
        """Construct the LangGraph StateGraph."""
        graph = StateGraph(ReportState)

        graph.add_node("fetch_data", self._node_fetch_data)
        graph.add_node("primary_analysis", self._node_primary_analysis)
        graph.add_node("verification", self._node_verification)
        graph.add_node("synthesize", self._node_synthesize)
        graph.add_node("send_email", self._node_send_email)

        graph.set_entry_point("fetch_data")
        graph.add_edge("fetch_data", "primary_analysis")
        graph.add_edge("primary_analysis", "verification")
        graph.add_edge("verification", "synthesize")
        graph.add_edge("synthesize", "send_email")
        graph.add_edge("send_email", END)

        return graph

    # Graph nodes
    async def _node_fetch_data(self, state: ReportState) -> dict:
        """Fetch portfolio data from Kite MCP."""
        logger.info("▶ Node 1/5: fetch_data")

        session = state["session"]
        userinfo = await session.call_tool("get_profile")
        holdings = await session.call_tool("get_holdings")
        mf_holdings = await session.call_tool("get_mf_holdings")

        logger.info("  ✔ Data fetched for %s", userinfo.get("user_name", "unknown"))

        return {
            "userinfo": userinfo,
            "holdings_json": holdings,
            "mf_holdings_json": mf_holdings,
            "holdings_formatted": PortfolioUtils.format_holdings(holdings),
            "mf_formatted": PortfolioUtils.format_mf_holdings(mf_holdings),
        }

    async def _node_primary_analysis(self, state: ReportState) -> dict:
        """Primary LLM analysis with tool use."""
        logger.info("▶ Node 2/5: primary_analysis (%s / %s)",
                     self._cfg.primary.name, self._cfg.primary.model)

        llm = self._primary_llm
        if self._tools:
            llm = llm.bind_tools([t for t in self._tools])

        user_msg = build_analysis_message(
            investor_name=state.get("userinfo", {}).get("user_name", "Investor"),
            holdings_data=state.get("holdings_formatted", ""),
            mf_holdings_data=state.get("mf_formatted", ""),
        )

        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ]

        draft = await self._react_loop(llm, messages, "primary_analysis")
        logger.info("  ✔ Draft report: %d chars", len(draft))
        return {"draft_report": draft}

    async def _node_verification(self, state: ReportState) -> dict:
        """Verification LLM with tool use."""
        logger.info("▶ Node 3/5: verification (%s / %s)",
                     self._cfg.verification.name, self._cfg.verification.model)

        llm = self._verification_llm
        if self._tools:
            llm = llm.bind_tools([t for t in self._tools])

        limit = self._cfg.tool_output_limit
        user_msg = build_verification_message(
            draft_report=state.get("draft_report", ""),
            holdings_data=state.get("holdings_json", "")[:limit],
            mf_holdings_data=state.get("mf_holdings_json", "")[:limit],
        )

        messages = [
            SystemMessage(content=VERIFICATION_PROMPT),
            HumanMessage(content=user_msg),
        ]

        feedback = await self._react_loop(llm, messages, "verification")
        logger.info("  ✔ Verification feedback: %d chars", len(feedback))
        return {"verification_feedback": feedback}

    async def _node_synthesize(self, state: ReportState) -> dict:
        """Final synthesis — no tools."""
        logger.info("▶ Node 4/5: synthesize (%s / %s)",
                     self._cfg.synthesis.name, self._cfg.synthesis.model)

        user_msg = build_synthesis_message(
            draft_report=state.get("draft_report", ""),
            verification_feedback=state.get("verification_feedback", ""),
        )

        messages = [
            SystemMessage(content=SYNTHESIS_PROMPT),
            HumanMessage(content=user_msg),
        ]

        response = await self._synthesis_llm.ainvoke(messages)
        report = response.content or "Error: empty synthesis"
        logger.info("  ✔ Final report synthesised (%d chars)", len(report))
        return {"final_report": report}

    async def _node_send_email(self, state: ReportState) -> dict:
        """Generate charts and send email."""
        logger.info("▶ Node 5/5: send_email")
        from src.mailer import Mailer
        from src.charts import ChartGenerator

        email = state.get("userinfo", {}).get("email")
        if not email:
            logger.error("  ✘ No email in user profile")
            return {"error": "No email address in user profile"}

        charts: list = []
        try:
            generator = ChartGenerator(
                state.get("holdings_json", "[]"),
                state.get("mf_holdings_json", "[]"),
            )
            charts = generator.generate_all()
            logger.info("  📊 Generated %d chart(s)", len(charts))
        except Exception as e:
            logger.warning("  ⚠ Charts failed: %s", e)

        try:
            mailer = Mailer()
            mailer.send(email, state.get("final_report", ""), image_attachments=charts or None)
            logger.info("  ✔ Email sent to %s", email)
        except Exception as e:
            logger.exception("  ✘ Email failed")
            return {"error": str(e)}

        return {}

    # ReAct loop for LangChain messages
    async def _react_loop(
        self,
        llm: ChatOpenAI,
        messages: list,
        step_name: str,
    ) -> str:
        """Run a ReAct loop using LangChain message types."""
        max_iter = self._cfg.max_tool_iterations

        for iteration in range(1, max_iter + 1):
            try:
                response: AIMessage = await llm.ainvoke(messages)
            except Exception as e:
                logger.error("  ✘ LLM call failed at iteration %d: %s", iteration, e)
                return f"Error: LLM call failed — {e}"

            # No tool calls → done
            if not response.tool_calls:
                content = response.content or ""
                if content:
                    logger.info("  ✔ %s completed after %d iteration(s)", step_name, iteration)
                    return content
                logger.warning("  ⚠ Empty response at iteration %d", iteration)
                continue

            # Has tool calls → execute them
            messages.append(response)

            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]
                tool_id = tc["id"]

                logger.debug("  🔧 %s(%s)", tool_name, json.dumps(tool_args)[:200])

                try:
                    result = await self._execute_tool(tool_name, tool_args)
                except Exception as e:
                    result = f"Error: {e}"

                messages.append(ToolMessage(
                    content=str(result)[:self._cfg.tool_output_limit],
                    tool_call_id=tool_id,
                ))

            logger.info("  ↻ %s iteration %d: %d tool call(s)",
                        step_name, iteration, len(response.tool_calls))

        logger.warning("  ⚠ %s hit max iterations (%d)", step_name, max_iter)
        return f"Error: {step_name} reached max {max_iter} iterations"

    # Tool execution
    async def _execute_tool(self, name: str, args: dict) -> str:
        """Execute a single tool by name."""
        if name == "web_search":
            return self._execute_web_search(args)

        # MCP tool
        raw = await self._session.call_tool(name, args)
        if isinstance(raw, (dict, list)):
            return json.dumps(raw, default=str)
        return str(raw)

    def _execute_web_search(self, args: dict) -> str:
        """Web search via Tavily API."""
        query = args.get("query", "")
        if not query:
            return "Error: empty query"
        if not self._tavily_client:
            return "Error: TAVILY_API_KEY not configured"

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

    # Tool building
    async def _build_tools(self) -> None:
        """Build LangChain StructuredTool objects from MCP + web search."""
        self._tools = []
        self._tool_map = {}

        # MCP tools → StructuredTool wrappers
        mcp_tools = await self._session.list_tools()
        for t in mcp_tools:
            schema = getattr(t, "inputSchema", None) or {}
            properties = schema.get("properties", {})
            required = schema.get("required", [])

            # Build parameter descriptions
            param_desc = []
            for pname, pinfo in properties.items():
                desc = pinfo.get("description", pname)
                ptype = pinfo.get("type", "string")
                req = " (required)" if pname in required else ""
                param_desc.append(f"  - {pname} ({ptype}){req}: {desc}")

            full_desc = (getattr(t, "description", "") or t.name)
            if param_desc:
                full_desc += "\n\nParameters:\n" + "\n".join(param_desc)

            tool = StructuredTool.from_function(
                func=lambda **kwargs: "",  # Placeholder
                name=t.name,
                description=full_desc,
                args_schema=None,
            )
            if schema:
                tool.args_schema = None  # Remove auto-generated schema
            self._tools.append(tool)
            self._tool_map[t.name] = tool

        # Web search tool
        web_tool = StructuredTool.from_function(
            func=lambda query="": "",
            name="web_search",
            description=(
                "Search the web for latest market news, stock analysis, "
                "mutual fund reviews, and financial data."
            ),
        )
        self._tools.append(web_tool)
        self._tool_map["web_search"] = web_tool

        logger.info("  Built %d LangChain tools (%d MCP + 1 web_search)",
                     len(self._tools), len(self._tools) - 1)

    # Helpers
    def _make_llm(self, provider: ProviderConfig) -> ChatOpenAI:
        """Create a ChatOpenAI instance for the given provider."""
        return ChatOpenAI(
            model=provider.model,
            api_key=provider.api_key,
            base_url=provider.base_url,
            temperature=self._cfg.temperature,
        )


