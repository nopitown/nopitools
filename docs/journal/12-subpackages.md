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
  api/       server, icon_me, post_me, deps, middleware
  assets/    cli
```

- **Grouped by tool, not by layer.** What changes together lives together: a new Post me feature touches `post_me/`, not three folders.
- **`core/` is what tools share.** The agent loop, image helpers, the Gemini models, the daily quota and run records. Quota and runs know nothing about HTTP (Redis and `meta.json` files), so they're not API code; `api/` keeps only what needs a request: routers, the client-secret middleware (`middleware.py`) and request helpers like the caller's IP (`deps.py`). `config.py` stays at the top because everything reads it.
- **The API has one file per tool.** `api/icon_me.py` and `api/post_me.py` each hold an `APIRouter` with their routes and request models. `api/server.py` only builds the app: the client secret, error responses, `/health` and the routers. `api/deps.py` has what routes share: settings, the Gemini models and the post loader. Routes call those directly, after validating the request, so a bad request still gets its 422 before any setup check, and both come before reserving units.
- **Commands didn't change.** `uvicorn nopitools.api:app` still works: `api/__init__.py` builds the app on first access. `nopitools-assets` now points to `nopitools.assets.cli:main`.

## What we learned

The API module couldn't be called `api/app.py`: `nopitools.api.app` would then be the submodule, and uvicorn would get a module instead of the FastAPI app. It's `api/server.py`.
