# 12 · One package per tool

## The problem

Thirteen modules sat side by side in `src/nopitools/`. Nothing said that `visuals.py` and `directus.py` only serve Post me, or that `quota.py` and `security.py` only matter to the HTTP API. Adding a third tool would have made the flat list longer and harder to read.

## What changed

```
nopitools/
  config.py
  core/      agent, images, models, quota, runs   (shared by every tool)
  icon_me/   run
  post_me/   run, visuals, directus
  api/       server, icon_me, post_me, middleware, rate_limit
  assets/    cli
```

- **Grouped by tool, not by layer.** What changes together lives together: a new Post me feature touches `post_me/`, not three folders.
- **`core/` is what tools share.** The agent loop, image helpers, the Gemini models, the daily quota and run records. Quota and runs know nothing about HTTP (Redis and `meta.json` files), so they're not API code; `api/` keeps only what needs a request: routers, the client-secret middleware (`middleware.py`) and the HTTP side of the daily limit (`rate_limit.py`). `config.py` stays at the top because everything reads it.
- **The API has one file per tool.** `api/icon_me.py` and `api/post_me.py` each hold an `APIRouter` with their routes and request models. `api/server.py` only builds the app: the client secret, the Gemini models, error responses, `/health` and the routers. Helpers are split by domain, not gathered in a `deps.py`: `rate_limit.py` (the caller's IP and reserving units for them; the Redis counting stays in `core/quota.py`), and Post me's Directus loader lives in `api/post_me.py`, its only user. Routes call them directly, after validating the request, so a bad request still gets its 422 before any setup check, and both come before reserving units.
- **No Gemini, no server.** The key and model names are required settings, and `create_app` builds the models at startup. They used to be built on first use so the server could start without a key, but a server that can't generate anything shouldn't look healthy. Building them makes no network call (about 2 ms). `create_app` takes no models: tests replace `core.models.text_model` and `image_model` with fakes, so the app code has no test-only parameters.
- **Commands didn't change.** `uvicorn nopitools.api:app` still works: `api/__init__.py` builds the app on first access. `nopitools-assets` now points to `nopitools.assets.cli:main`.

## What we learned

The API module couldn't be called `api/app.py`: `nopitools.api.app` would then be the submodule, and uvicorn would get a module instead of the FastAPI app. It's `api/server.py`.
