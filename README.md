# Nopitools

A small personal API with two agent-powered tools, built with LangChain and Gemini:

- **Icon me:** turns one illustration into variations to use as small icons.
- **Post me:** reads a post from Directus and writes a LinkedIn draft plus an infographic that summarises it.

It is protected by a client secret and daily limits, so it can move to production later.

## Setup

```bash
uv sync
cp .env.example .env   # then fill in the values
```

Every setting, including all limits, lives in `.env`. See `.env.example` for the full list.

## Run

Start Redis (it keeps the daily counts):

```bash
docker compose up -d
```

Then start the API:

```bash
uv run uvicorn nopitools.api:create_app --factory --no-proxy-headers
```

`--no-proxy-headers` stops Uvicorn from trusting `X-Forwarded-For` on its own. The app decides that itself, using `TRUSTED_PROXIES`.

Every request needs the client secret:

```bash
curl -H "X-Client-Secret: $CLIENT_SECRET" http://localhost:8000/health
```

A missing or wrong secret gets `403`. Interactive docs (`/docs`) are turned off.

## Daily limits

Limits count **generated outputs**, not requests: each icon, LinkedIn draft or infographic uses 1. An Icon me request for 4 icons uses 4; a Post me request uses 2.

| Setting | Default | Meaning |
|---|---|---|
| `DAILY_LIMIT_PER_IP` | 10 | Outputs one IP can generate per day |
| `DAILY_LIMIT_TOTAL` | 30 | Outputs everyone together can generate per day |
| `AGENT_MODEL_CALL_LIMIT` | 10 | Most times an agent may call the text model in one request |
| `AGENT_TOOL_CALL_LIMIT` | 10 | Most tool calls an agent may make in one request |

Days reset at midnight UTC. Over a limit gets `429`. If Redis is down, requests get `503` rather than running without limits.

Outputs are reserved before generation starts and aren't refunded if it fails, so a failing request can't be retried for free forever.

## Icon me

Send one illustration and describe each variation you want. Each variation becomes one icon and uses 1 unit of your daily limit.

```bash
curl -X POST http://localhost:8000/icon-me \
  -H "X-Client-Secret: $CLIENT_SECRET" \
  -F "illustration=@my-illustration.png" \
  -F "variations=waving" \
  -F "variations=holding a laptop"
```

Reply:

```json
{"files": ["output/icon-me/<run-id>/icon-1.png", "output/icon-me/<run-id>/icon-2.png"]}
```

- The illustration must be PNG, JPEG or WEBP, up to `MAX_UPLOAD_MB`. It's kept in `input/`.
- The most variations per request is `min(AGENT_TOOL_CALL_LIMIT, AGENT_MODEL_CALL_LIMIT - 1)`: 9 with the defaults.
- If any icon can't be generated (for example the model refuses), you get `502` and the units are still used.

## Private folders

`input/`, `templates/` and `output/` are ignored by git. Your reference images, templates and generated files stay on your machine.

## Tests

```bash
uv run pytest
```

Tests use fake models and a fake Redis, so they cost nothing and need no network.

## Learning journal

`docs/journal/` has one entry per build step: what we did, why, and what we learned. It's raw material for a blog post.
