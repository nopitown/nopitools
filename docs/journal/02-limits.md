# 02 · Daily limits with Redis

## What we did

- Redis runs in Docker through `docker-compose.yml`. No Dockerfile for the app yet: it runs directly with `uv`.
- Two counters per day: one per IP, one for everyone. Both limits come from `.env`.
- Going over gets `429`. If Redis is down, requests get `503`.

## Decision: count outputs, not requests

My first idea was "queries per day". But one request can ask for 1 icon or 50, and images are what cost money. So each generated thing counts as 1: an icon, a LinkedIn draft, an infographic. A Post me request uses 2.

The agent also calls the text model several times while it works. Those calls don't count towards the daily limit; instead each request has a hard cap on model and tool calls (next entry).

## Decision: reserve before, never refund

The units are taken from the allowance *before* the agent starts, and not given back if generation fails. Otherwise a request that always fails halfway could be retried forever, each time costing real model calls.

## Making the check race-proof

The naive version reads the counter, compares it with the limit, then increments it. Two requests arriving at the same moment can both read "9 of 10", both pass, and end at 11.

Redis can run a small Lua script atomically: nothing else runs in between. The script checks *both* counters first and only then increments both. A request that's too big changes nothing, so asking for 50 icons when you have 3 left doesn't burn your 3.

Keys look like `quota:2026-12-08:ip:1.2.3.4` and expire after 48 hours, so old days clean themselves up. The date is UTC, so the day resets at midnight UTC.

## Decision: fail closed

If Redis can't be reached, requests are refused instead of running without limits. For a tool that spends money, "temporarily unavailable" is better than "temporarily unlimited".

## Gotcha

Unit tests use `fakeredis`, which emulates Lua scripts. Because a fake can behave slightly differently, I also ran the script once against the real Redis in Docker and checked it refused the third unit and set the 48-hour expiry.
