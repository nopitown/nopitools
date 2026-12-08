# 01 · Setup and the client secret

## What we did

- Planned before coding: a design doc (`docs/superpowers/specs/`) and a step-by-step plan (`docs/superpowers/plans/`).
- Added the libraries: `langchain-google-genai` (Gemini), `langchain-mcp-adapters` (to talk to Directus over MCP), `redis`, `pydantic-settings`, plus `pytest` and `fakeredis` for tests.
- Moved every setting into `.env`, read by one `Settings` class.
- Every request must send `X-Client-Secret`. Wrong or missing gets `403`.
- Made `input/`, `templates/` and `output/` ignored by git.

## Why

- **One settings class.** All the knobs (limits, model names, Directus address) live in one place and can change without touching code. Pydantic also validates them: the app refuses to start if `CLIENT_SECRET` is missing or shorter than 16 characters. A secret that is accidentally empty would let everyone in, so failing loudly at start is safer.
- **Constant-time comparison.** The secret is compared with `secrets.compare_digest`. A normal `==` stops at the first wrong character, so in theory an attacker could time responses to guess it one character at a time.
- **The secret is checked first**, before limits. An unknown caller shouldn't be able to use up anyone's daily allowance.
- **Docs are turned off.** `/docs` would advertise every endpoint to anyone who finds the server.

## Something I didn't expect: the caller's IP is easy to fake

Daily limits are per IP, so "which IP is this?" matters. Requests can carry an `X-Forwarded-For` header that claims an original IP, and anyone can set it. If the app believed it, someone could send a different fake IP every time and never hit their limit.

So the app only trusts that header when the connection comes from a proxy listed in `TRUSTED_PROXIES` (empty by default). Even then it reads the list from the right, because the leftmost entries are whatever the caller wrote.

Uvicorn, the server, has its own setting that trusts this header from localhost. We start it with `--no-proxy-headers` so only the app decides.

## Tests

Seven tests: missing secret, wrong secret, right secret, docs disabled, refusing to start without a secret, and the two IP cases.

## Found in review: "checked first" wasn't really first

At the end of the build, a fresh reviewer found that the secret was checked as a FastAPI *dependency*, and FastAPI reads and parses the request body before running dependencies. So a caller without the secret could still upload a big file or send broken JSON and get a `400`/`422` back, which also gave away the endpoints' shape.

The fix was to move the check into a small ASGI middleware, which runs before anything reads the body. Now a wrong secret gets `403` and nothing else happens. A test sends unauthenticated broken JSON and a 2 MB upload and expects `403` for both.

Lesson: "this check runs first" is something to test, not assume.
