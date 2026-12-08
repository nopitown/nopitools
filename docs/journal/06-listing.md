# 06 · Listing past runs

## What we did

`GET /icon-me` and `GET /post-me` list what's been generated, newest first. Same paths as the generating endpoints, different HTTP method: `POST` makes something, `GET` reads.

## How it knows what exists

There's no database. Each finished run writes a small `meta.json` next to its files: when it ran, and what was asked (the variations, or the post ID). Listing reads those files and sorts them by time.

The `meta.json` is written only after the run succeeds, so failed or half-finished runs simply don't appear. That made "don't list failures" free: no status field, no cleanup.

## Decisions

- **Listing is free.** It only reads local files, so it doesn't touch the daily limits. It still needs the client secret.
- **A `limit`, 1 to 200.** The output folder only grows; a cap keeps each response small.
- **Paths, not files.** The list points to files on disk. That's enough while this runs on my machine; serving the images over the API is a separate step if it ever moves to a server.
