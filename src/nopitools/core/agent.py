"""Builds and runs a LangChain agent with hard caps on how much it can do."""

import logging

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain_core.messages import HumanMessage
from langgraph.errors import GraphRecursionError

from ..config import Settings
from .images import GenerationFailed

log = logging.getLogger("nopitools")


async def run_agent(model, tools: list, system_prompt: str, task: str, settings: Settings) -> None:
    """Run the agent loop until it answers, or raise GenerationFailed if it hits a cap.

    The agent's results are the files its tools write, so nothing is returned."""
    agent = create_agent(
        model,
        tools,
        system_prompt=system_prompt,
        middleware=[
            ModelCallLimitMiddleware(run_limit=settings.agent_model_call_limit, exit_behavior="error"),
            ToolCallLimitMiddleware(run_limit=settings.agent_tool_call_limit, exit_behavior="error"),
        ],
    )
    # LangGraph also has its own step limit; keep it above our caps so ours trigger first.
    steps = 4 * (settings.agent_model_call_limit + settings.agent_tool_call_limit) + 10
    try:
        await agent.ainvoke({"messages": [HumanMessage(task)]}, {"recursion_limit": steps})
    except (ModelCallLimitExceededError, ToolCallLimitExceededError, GraphRecursionError) as e:
        log.warning("Agent stopped at its cap: %s", e)
        raise GenerationFailed("Agent hit its call limit") from e
