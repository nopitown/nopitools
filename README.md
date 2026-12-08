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

```bash
uv run uvicorn nopitools.api:create_app --factory --no-proxy-headers
```

`--no-proxy-headers` stops Uvicorn from trusting `X-Forwarded-For` on its own. The app decides that itself, using `TRUSTED_PROXIES`.

Every request needs the client secret:

```bash
curl -H "X-Client-Secret: $CLIENT_SECRET" http://localhost:8000/health
```

A missing or wrong secret gets `403`. Interactive docs (`/docs`) are turned off.

## Private folders

`input/`, `templates/` and `output/` are ignored by git. Your reference images, templates and generated files stay on your machine.

## Tests

```bash
uv run pytest
```

Tests use fake models and a fake Redis, so they cost nothing and need no network.

## Learning journal

`docs/journal/` has one entry per build step: what we did, why, and what we learned. It's raw material for a blog post.
