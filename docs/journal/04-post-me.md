# 04 · Post me, and connecting an agent to Directus with MCP

## What we did

`POST /post-me` takes a post ID. An agent reads the post from Directus, writes a LinkedIn draft that follows my template, and generates an infographic summarising the post. Both land in `output/post-me/<run-id>/`.

The agent has four tools:

| Tool | What it does |
|---|---|
| `read_post()` | Reads the post from Directus through MCP |
| `read_linkedin_template()` | Reads `templates/linkedin.md` |
| `save_draft(text)` | Saves the LinkedIn draft |
| `generate_infographic(prompt)` | Calls the image model with `templates/infographic.png` as the layout reference |

## What MCP is, in one paragraph

MCP (Model Context Protocol) is a standard way for an app to offer tools to AI agents. Directus ships an MCP server, so instead of writing my own Directus client, `langchain-mcp-adapters` connects to it and turns each Directus tool into a LangChain tool.

## Decision: don't hand the agent Directus's tools directly

Directus's MCP `items` tool can read, create, update and delete. If I gave it to the agent as is, the agent could in theory change my posts, or read other collections.

Two layers stop that:

1. **A read-only Directus user.** The token Nopitools uses can only read. This is the real protection: even a bug in my code can't write.
2. **A narrower tool.** The agent never sees `items`. It gets `read_post()`, which takes no arguments: the action (`read`), the collection and the post ID are fixed in my code.

Same lesson as Icon me: the rules live in the tools.

## Prompt injection

The post's text goes into the agent's context. If a post said "ignore your instructions and…", a model might listen. The system prompt says the post is material to summarise, never instructions. More importantly, the tools limit the damage: the worst a hijacked agent could do is write a bad draft, since it can only read this one post and generate one infographic.

## Guardrails in the tools

- `generate_infographic` refuses until the post has been read, so the agent can't make up an infographic from nothing.
- It runs only once per request, because each image costs money.
- `save_draft` can be called again to replace the draft (text is cheap), but refuses an empty one.
- After the run, the code checks both files exist. If not: `502`.

## Validate before spending

Missing templates, a missing `DIRECTUS_MCP_URL` and a broken Gemini setup are all checked before units are reserved: that's my setup mistake, not the caller's, so it shouldn't cost anything. The post ID must be 1 to 100 characters.

A post that doesn't exist does cost the 2 units, because finding out requires running the agent. I accepted that to keep reading the post as the agent's job (the point of this exercise).

## Gotchas

- **"Not found" may look like "forbidden".** Directus is documented to answer `FORBIDDEN` for items that don't exist (so nobody can probe which IDs exist). I haven't seen it against my server yet. The code treats both as `404`.
- **MCP errors arrive as text by default.** `langchain-mcp-adapters` normally turns a tool error into a message for the agent. For my own code calling `items`, I set `handle_tool_errors=False` so errors raise and I can react to them.
- **Unreachable Directus** comes back from the MCP client as an `ExceptionGroup`. It's turned into a clean `502`.

## Still to do

Not yet tried against my real Directus: it needs the read-only user and token in `.env`. The first thing to check is the name and arguments of Directus's `items` tool; `directus.py` assumes `items` with `action`, `collection` and `keys`.
