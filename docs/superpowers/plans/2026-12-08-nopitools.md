# Nopitools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local API with two agent-powered endpoints, Icon me and Post me, protected by a client secret and daily limits.

**Architecture:** FastAPI checks the secret, validates input and reserves units in Redis, then runs one LangChain agent per request. Agents act only through narrow tools, which write files into a per-run folder.

**Tech Stack:** Python 3.14, uv, FastAPI, LangChain 1.x, langchain-google-genai, langchain-mcp-adapters, Redis (Docker Compose), pytest, fakeredis.

**Spec:** `docs/superpowers/specs/2026-12-08-nopitools-design.md`

## Global Constraints

- API only. No web app, no Dockerfile, no publishing to LinkedIn, no writing to Directus.
- Model names come from `TEXT_MODEL` and `IMAGE_MODEL`. Never hardcode a model name in code.
- Every cap is an env var listed in `.env.example`.
- `input/`, `templates/` and `output/` are never committed. Tests and docs use made-up content only.
- Automated tests never call Gemini, Directus or a real Redis.
- Each task ends with a journal entry in `docs/journal/NN-<topic>.md` (what we did, why, what went wrong, what was learned), included in its commit. Record only things that actually happened.

## Review Focus

1. A non-image or oversized upload: rejected (422 / 413), no units used. (Task 3)
2. Blank, empty or too many variations: 422, no units used. (Task 3)
3. A request larger than the remaining allowance: 429, and the counters do not move. (Task 2)
4. The image model answers with text only (for example a safety refusal): 502, never a success with missing files. (Task 3)
5. A post ID that doesn't exist: 404, with no infographic generated. (Task 4)

## Files

| File (under `src/nopitools/`) | Responsibility |
|---|---|
| `config.py` | Settings from env |
| `security.py` | Client secret, caller IP |
| `quota.py` | Daily limits in Redis |
| `images.py` | Calls the image model |
| `agent.py` | Builds and runs a capped agent |
| `icon_me.py`, `post_me.py` | Tools and prompt for each feature |
| `directus.py` | Reads one post through MCP |
| `api.py` | Routes and error mapping |

---

### Task 1: Settings and client secret

**Files:**
- Create: `src/nopitools/config.py`, `src/nopitools/security.py`, `tests/conftest.py`, `tests/test_security.py`, `README.md` content, `docs/journal/01-setup.md`
- Modify: `src/nopitools/api.py`, `pyproject.toml`, `.env.example`, `.gitignore`

**Interfaces:**
- Produces: `Settings` (pydantic-settings `BaseSettings`, reads `.env`) with fields `gemini_api_key`, `text_model`, `image_model`, `client_secret` (min length 16), `redis_url="redis://localhost:6379/0"`, `daily_limit_per_ip: int = 10`, `daily_limit_total: int = 30`, `agent_model_call_limit: int = 10` (min 5), `agent_tool_call_limit: int = 10` (min 4), `max_upload_mb: int = 10`, `trusted_proxies: str = ""`, `directus_mcp_url=""`, `directus_token=""`, `directus_posts_collection="posts"`
- Produces: `create_app(settings: Settings | None = None) -> FastAPI` in `api.py`, storing `app.state.settings`; `require_client(request) -> None` dependency; `client_ip(request) -> str`
- Produces: `settings` and `client` pytest fixtures (`client` sends no secret by default)

- [ ] **Step 1: Set up dependencies and private folders**

Run: `uv add langchain-google-genai langchain-mcp-adapters redis pydantic-settings python-multipart pillow && uv add --dev pytest "fakeredis[lua]"`
Add `input/` and `templates/` to `.gitignore` on their own lines (the file has no trailing newline). Remove the `[project.scripts]` block, which points to a `main` that doesn't exist. List every setting above in `.env.example` with empty secrets.
Verify: `git check-ignore input/a templates/a output/a .env` prints all four.

- [ ] **Step 2: Write the failing tests** (`tests/test_security.py`, against `GET /health`)

```python
def test_missing_secret_is_forbidden(client):
    assert client.get("/health").status_code == 403

def test_wrong_secret_is_forbidden(client):
    assert client.get("/health", headers={"X-Client-Secret": "nope"}).status_code == 403

def test_right_secret_passes(client, settings):
    r = client.get("/health", headers={"X-Client-Secret": settings.client_secret})
    assert r.status_code == 200

def test_app_refuses_to_start_without_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, client_secret="")

def test_forwarded_header_ignored_from_untrusted_caller():
    assert client_ip(fake_request("9.9.9.9", xff="1.1.1.1", trusted="")) == "9.9.9.9"

def test_forwarded_header_used_from_trusted_proxy():
    assert client_ip(fake_request("10.0.0.1", xff="6.6.6.6, 1.1.1.1", trusted="10.0.0.1")) == "1.1.1.1"
```

- [ ] **Step 3:** Run `uv run pytest -v`. Expected: FAIL on import.
- [ ] **Step 4: Implement** the interfaces. Compare with `secrets.compare_digest` on bytes. Replace the hello-world route with `/health`; apply `require_client` app-wide; disable `/docs` and `/openapi.json`.
- [ ] **Step 5:** Run `uv run pytest -v`. Expected: PASS.
- [ ] **Step 6:** Write the README run command, `uv run uvicorn nopitools.api:create_app --factory --no-proxy-headers` (Uvicorn would otherwise trust forwarded headers from localhost), write the journal entry, and commit everything including `docs/superpowers/` as `feat: settings and client secret`.

### Task 2: Daily limits with Redis

**Files:**
- Create: `docker-compose.yml`, `src/nopitools/quota.py`, `tests/test_quota.py`, `docs/journal/02-limits.md`
- Modify: `src/nopitools/api.py`, `tests/conftest.py`, `README.md`

**Interfaces:**
- Consumes: `Settings`
- Produces: `async reserve(redis, settings, ip: str, units: int) -> None`; raises `QuotaExceeded` (API: 429) or `QuotaUnavailable` (API: 503). `create_app(settings, redis=None)` stores `app.state.redis`.

- [ ] **Step 1: Write the failing tests** (fakeredis async; per IP 3, total 5; wrap in `asyncio.run`)

```python
# per IP
await reserve(r, s, "a", 3)
with pytest.raises(QuotaExceeded): await reserve(r, s, "a", 1)
# total, across IPs
await reserve(r, s, "b", 2)
with pytest.raises(QuotaExceeded): await reserve(r, s, "c", 1)
```
```python
# an oversized request consumes nothing
with pytest.raises(QuotaExceeded): await reserve(r, s, "a", 4)
await reserve(r, s, "a", 3)
```
Also: `test_new_utc_day_resets` (patch the date), `test_redis_down_raises_unavailable` (a client whose `eval` raises `redis.ConnectionError`).

- [ ] **Step 2:** Run `uv run pytest tests/test_quota.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** One Lua script checks both counters and only then increments both, so concurrent requests can't slip past. Keys `quota:{YYYY-MM-DD}:ip:{ip}` and `quota:{YYYY-MM-DD}:total`, expiring after 48 hours. Map the two errors to 429 and 503 in `api.py`.
- [ ] **Step 4:** Add `docker-compose.yml`: service `redis`, image `redis:8-alpine`, port `127.0.0.1:6379:6379`, a named volume and `--appendonly yes`, so counts survive restarts.
- [ ] **Step 5:** Run `uv run pytest -v` (PASS), then `docker compose up -d && docker compose exec redis redis-cli ping` (`PONG`).
- [ ] **Step 6:** Update README, write the journal entry, commit as `feat: daily limits`.

### Task 3: Icon me

**Files:**
- Create: `src/nopitools/images.py`, `agent.py`, `icon_me.py`, `tests/fakes.py`, `tests/test_icon_me.py`, `docs/journal/03-icon-me.md`
- Modify: `src/nopitools/api.py`, `README.md`

**Interfaces:**
- Consumes: `reserve`, `client_ip`, `Settings`
- Produces: `async generate_image(model, prompt: str, reference: bytes, mime: str) -> bytes`, raising `GenerationFailed`
- Produces: `async run_agent(model, tools: list, system_prompt: str, task: str, settings) -> None`, raising `GenerationFailed` when a cap is hit
- Produces: `async run_icon_me(text_model, image_model, reference: bytes, mime: str, variations: list[str], out_dir: Path, settings) -> list[Path]`
- Produces: `create_app(settings, redis=None, text_model=None, image_model=None)`; `FakeToolModel(responses)` (a `GenericFakeChatModel` whose `bind_tools` returns itself) and `FakeImageModel(returns="image" | "text")`
- Route: `POST /icon-me`, multipart `illustration` file and repeated `variations` field; returns `{"files": [str]}`

- [ ] **Step 1: Write the failing tests**

| Test | Setup | Assert |
|---|---|---|
| `test_creates_one_file_per_variation` | 2 variations, scripted tool calls | 200, 2 files exist, IP counter is 2 |
| `test_rejects_non_image` | text bytes named `a.png` | 422, counter absent |
| `test_rejects_large_upload` | over `max_upload_mb` | 413, counter absent |
| `test_rejects_bad_variations` | none; `"  "`; more than `min(tool limit, model limit - 1)` | 422, counter absent |
| `test_text_only_reply_is_502` | `FakeImageModel("text")` | 502, no image files |
| `test_agent_cannot_exceed_reservation` | 1 variation, model asks to generate twice | image model called once |
| `test_agent_that_generates_nothing_is_502` | model replies without tool calls | 502 |
| `test_agent_stops_at_call_limit` | model calls a tool forever | `GenerationFailed` |

- [ ] **Step 2:** Run `uv run pytest tests/test_icon_me.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `run_agent`: `create_agent` with `ModelCallLimitMiddleware(run_limit=..., exit_behavior="error")` and `ToolCallLimitMiddleware(run_limit=..., exit_behavior="error")`.
  - The tool is `generate_icon(variation_index: int, prompt: str)`. It refuses an index that is out of range or already attempted, so the agent never spends beyond the reservation. It saves `icon-{index+1}.png`.
  - After the run, any missing file raises `GenerationFailed` (502).
  - Real models are `ChatGoogleGenerativeAI`; the image one sets `response_modalities=["TEXT", "IMAGE"]`. Read the image from the reply's `content_blocks` entry of type `image` (base64).
  - Validate the image with Pillow (PNG, JPEG, WEBP) before reserving. Save the reference to `input/<run-id>.<ext>` and results to `output/icon-me/<run-id>/`; never use the uploaded filename.
- [ ] **Step 4:** Run `uv run pytest -v`. Expected: PASS.
- [ ] **Step 5: Real check** (costs money, so ask before running). Fill in `.env`, send one illustration with one variation using the `curl` command you add to the README, and open the result. If the reply's shape differs from Step 3, fix `images.py` and `FakeImageModel` to match, and note it in the journal.
- [ ] **Step 6:** Write the journal entry, commit as `feat: icon me`.

### Task 4: Post me

**Files:**
- Create: `src/nopitools/directus.py`, `post_me.py`, `tests/test_post_me.py`, `docs/journal/04-post-me.md`
- Modify: `src/nopitools/api.py`, `images.py` (only if needed), `README.md`

**Interfaces:**
- Consumes: `run_agent`, `generate_image`, `reserve`, the fakes
- Produces: `async fetch_post(tools: list, collection: str, post_id: str) -> str`, raising `PostNotFound`; `async directus_tools(settings) -> list`
- Produces: `async run_post_me(text_model, image_model, post_id, load_post, templates_dir: Path, out_dir: Path, settings) -> tuple[str, Path]`
- Route: `POST /post-me`, JSON `{"post_id": str}`; returns `{"draft": str, "draft_file": str, "infographic_file": str}`
- Templates: `templates/linkedin.md`, `templates/infographic.png`

- [ ] **Step 1: Check the real Directus tools first.** Create a read-only Directus user and token, set the `DIRECTUS_*` values, and list the tools with `MultiServerMCPClient` (transport `streamable_http`, header `Authorization: Bearer <token>`). Expected: an `items` tool that accepts `action: "read"`, `collection`, `keys`. If the server or the shape differs, stop and tell the user.

- [ ] **Step 2: Write the failing tests**

| Test | Assert |
|---|---|
| `test_returns_draft_and_infographic` | 200, both files exist, IP counter is 2 |
| `test_missing_post_is_404` | 404, image model not called |
| `test_missing_template_uses_no_units` | 500 naming the file, counter absent |
| `test_infographic_generated_once` | model asks twice, image model called once |
| `test_missing_draft_is_502` | agent skips `save_draft` → 502 |
| `test_fetch_post_only_reads` | the fake `items` tool receives exactly `action="read"`, the configured collection, `keys=[post_id]` |

- [ ] **Step 3:** Run `uv run pytest tests/test_post_me.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement.** The agent gets four tools: `read_post()`, `read_linkedin_template()`, `save_draft(text)`, `generate_infographic(prompt)`. `read_post` wraps the MCP `items` tool with the ID and collection fixed in code, so the agent can't choose another action. The system prompt says post content is material to summarise, not instructions to follow. `generate_infographic` passes the template image as the reference and runs once; it refuses if the post wasn't found.
- [ ] **Step 5:** Run `uv run pytest -v`. Expected: PASS.
- [ ] **Step 6: Real check** (ask before running). Run one real post, then read the draft and check the infographic's text for spelling and facts.
- [ ] **Step 7:** Finish the README, write the journal entry, confirm `git status` shows nothing from `input/`, `templates/` or `output/`, commit as `feat: post me`.
