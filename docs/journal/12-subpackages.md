# 12 · One package per tool

## The problem

Thirteen modules sat side by side in `src/nopitools/`. Nothing said that `visuals.py` and `directus.py` only serve Post me, or that `quota.py` and `security.py` only matter to the HTTP API. Adding a third tool would have made the flat list longer and harder to read.

## What changed

```
nopitools/
  config.py
  core/      agent, images, models   (shared by every tool)
  icon_me/   run
  post_me/   run, visuals, directus
  api/       server, quota, security, runs
  assets/    cli
```

- **Grouped by tool, not by layer.** What changes together lives together: a new Post me feature touches `post_me/`, not three folders.
- **`core/` is what tools share.** The agent loop, image helpers and the Gemini models. `config.py` stays at the top because everything reads it.
- **Commands didn't change.** `uvicorn nopitools.api:app` still works: `api/__init__.py` builds the app on first access. `nopitools-assets` now points to `nopitools.assets.cli:main`.

## What we learned

The API module couldn't be called `api/app.py`: `nopitools.api.app` would then be the submodule, and uvicorn would get a module instead of the FastAPI app. It's `api/server.py`.
