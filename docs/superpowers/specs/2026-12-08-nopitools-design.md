# Nopitools design

Date: 2026-12-08. Status: approved.

## Intent

A personal, local API with two features, built to be safe enough to move to production later and to learn agents along the way. The learning will become a blog post.

- **Icon me:** make versions of an illustration to use as small icons on a website.
- **Post me:** read a post from Directus, then produce a LinkedIn draft with its highlights and an infographic summarising it for people who won't visit the site.

## Goals

- Both features run on LangChain agents with Gemini models, including Nano Banana for images.
- Daily limits per IP and in total, both set in `.env`.
- Requests without the expected client secret are refused.
- Inputs, templates and outputs never enter git.
- The work is documented well enough to write a blog post from.

## Non-goals

- No web app or other client. API only.
- No publishing to LinkedIn and no writing to Directus.
- No background job queue.
- No deployment in this round.

## Anti-goals

- A request that can run up an unbounded bill.
- Private material (references, templates, outputs, secrets, post content) appearing in git or in the docs.

## Approaches

| Approach | Trade-off |
|---|---|
| A. Direct pipelines | Simplest and most predictable, but nothing agentic to learn. |
| **B. Agent (chosen)** | Flexible and the thing to learn. Cost and behaviour vary, so it needs hard limits. |
| C. Background jobs | Copes with slow generation, but adds a worker and status tracking. |

Chosen: **B**, because learning agents is part of the point.

## Design

Python 3.14, FastAPI, LangChain 1.x `create_agent`, Redis. Model names come from `TEXT_MODEL` and `IMAGE_MODEL`.

### Endpoints

| Endpoint | Input | Output |
|---|---|---|
| `POST /icon-me` | one illustration file, a list of variation descriptions | paths of the saved images |
| `POST /post-me` | a Directus post ID | the draft text, plus paths of the saved draft and infographic |

Results are written to `output/<feature>/<run-id>/`.

### Agents

One agent per feature. Each gets only the tools it needs.

- **Icon me:** writes an image prompt for each variation and calls `generate_icon`, which sends the prompt and reference to the image model.
- **Post me:** fetches the post with the Directus MCP tools (through `langchain-mcp-adapters`), reads the templates, writes the draft with `save_draft`, and calls `generate_infographic` once.

Every cap is an environment variable, listed in `.env.example`, so it can be changed without touching code: the two daily limits and the per-run model and tool call limits.

Limits on every run:
- `ModelCallLimitMiddleware` and `ToolCallLimitMiddleware` cap the loop.
- Image tools refuse to generate more than the request reserved.
- A run that ends without its expected files returns an error, not a partial success.

### Directus

Directus tools can write as well as read, so the token given to Nopitools belongs to a **read-only Directus user**. Filtering tool names in code is a second layer, not the protection.

### Protection

Checked in this order:

1. **Client secret:** `X-Client-Secret` header, compared with `CLIENT_SECRET` in constant time. Wrong or missing gets 403 and uses no quota. If `CLIENT_SECRET` is unset, the app does not start.
2. **Daily limits:** `DAILY_LIMIT_PER_IP` and `DAILY_LIMIT_TOTAL`. Over either gets 429.

What counts is **generated outputs**: each icon, draft or infographic is one unit, so a Post me request is 2. Units are reserved in Redis atomically before the agent starts and are not returned if generation fails. Days reset at midnight UTC. If Redis is unreachable, requests are refused (503).

The IP is the connecting address. `X-Forwarded-For` is ignored unless a trusted proxy is configured, because callers can fake it.

The units do not count the agent's text model calls; the middleware caps those per request.

### Local setup

Redis runs through Docker Compose (`docker-compose.yml`). The app itself runs directly on the machine. No Dockerfile for now, since this isn't going to production yet.

### Private files

`input/`, `templates/` and `output/` are gitignored. Only `output/` is today.

### Documentation

- `README.md`: setup, `.env` settings, how to call each endpoint.
- `docs/journal/`: one short entry per step of the build: what we did, why, what went wrong, what was learned. This is the raw material for the blog post.
- Docs use made-up examples, never real posts, templates or images.

### Testing

Automated tests use fake models and a fake Redis, so they cost nothing. They cover the secret, both limits, the unit counting and the agent's caps. Real Gemini and Directus calls are checked by hand.

## Assumptions to confirm

1. The local Directus MCP is the one built into Directus (an HTTP address ending in `/mcp`, with a token).
2. Templates are a text or Markdown file for the LinkedIn draft and an image for the infographic layout.
3. Variations are described in each request, for example "waving" or "with a laptop".

## Left to the builder

Module layout, prompts, the default cap values, Redis key names, and file naming.
