"""Reads one post from Directus through its MCP server.

Use a token from a read-only Directus user: Directus's MCP tools can also
create, update and delete, and the token is the real protection."""

import json
import logging

from langchain_core.tools import ToolException
from langchain_mcp_adapters.client import MultiServerMCPClient

from ..config import Settings
from ..core.images import GenerationFailed


log = logging.getLogger("nopitools")


class PostNotFound(Exception):
    pass


async def directus_tools(settings: Settings) -> list:
    if not settings.directus_mcp_url:
        raise GenerationFailed("DIRECTUS_MCP_URL is not set")
    client = MultiServerMCPClient(
        {
            "directus": {
                "transport": "streamable_http",
                "url": settings.directus_mcp_url,
                "headers": {"Authorization": f"Bearer {settings.directus_token}"},
            }
        },
        # Raise on Directus errors instead of turning them into text.
        handle_tool_errors=False,
    )
    try:
        return await client.get_tools()
    except Exception as e:
        log.warning("Can't reach Directus MCP at %s: %r", settings.directus_mcp_url, e)
        raise GenerationFailed(f"Can't reach Directus MCP: {type(e).__name__}") from e


def _as_text(result) -> str:
    if isinstance(result, tuple):  # (content, artifact)
        result = result[0]
    if isinstance(result, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in result)
    return "" if result is None else str(result)


def _is_empty(text: str) -> bool:
    try:
        data = json.loads(text)
    except ValueError:
        return not text.strip()
    if isinstance(data, dict) and "data" in data:
        data = data["data"]
    return data in (None, [], {})


async def fetch_post(tools: list, collection: str, post_id: str) -> str:
    """Return the post as JSON text. Only ever calls `items` with action `read`."""
    items = next((t for t in tools if t.name == "items"), None)
    if items is None:
        log.warning("Directus MCP tools: %s", [t.name for t in tools])
        raise GenerationFailed("Directus MCP has no 'items' tool")
    try:
        result = await items.ainvoke({"action": "read", "collection": collection, "keys": [post_id]})
    except ToolException as e:
        # Directus answers FORBIDDEN for items that don't exist, so we can't
        # tell "missing" from "not allowed". Both mean: no post for you.
        # The real error is logged, since a setup mistake (wrong collection,
        # token without access) looks exactly the same from outside.
        log.warning("Directus items read failed for %s/%s: %s", collection, post_id, e)
        raise PostNotFound(post_id) from e
    except Exception as e:
        log.warning("Directus items call failed: %r", e)
        raise GenerationFailed(f"Directus MCP error: {type(e).__name__}") from e
    text = _as_text(result)
    if _is_empty(text):
        log.warning("Directus returned no item for %s/%s", collection, post_id)
        raise PostNotFound(post_id)
    return text


async def load_post(settings: Settings, post_id: str) -> str:
    tools = await directus_tools(settings)
    return await fetch_post(tools, settings.directus_posts_collection, post_id)
