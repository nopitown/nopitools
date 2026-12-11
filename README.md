# Nopitools

A small personal API with two agent-powered tools, built with LangChain and Gemini:

- **Icon me:** turns one illustration into variations to use as small icons.
- **Post me:** reads a post from Directus and writes a LinkedIn draft plus an infographic that summarises it.

It is protected by a client secret and daily limits, so it can move to production later.

## How it works

### Architecture

Code is grouped by tool. `api/` is the only HTTP layer: it validates the request and calls the tool, the tools do the work, and `core/` holds what they share. Arrows point to what each part uses; nothing points back up.

```mermaid
flowchart TD
    client([Client]) -->|X-Client-Secret| mw

    subgraph api ["api/  (HTTP only)"]
        mw["middleware.py<br/>ClientSecretMiddleware<br/>403 before the body is read"]
        server["server.py<br/>create_app: Gemini models,<br/>error to status, /health"]
        r_icon["icon_me.py<br/>/icon-me"]
        r_post["post_me.py<br/>/post-me, /post-me/assets"]
        limit["rate_limit.py<br/>reserve_for_caller, caller_ip"]
        mw --> server
        server --> r_icon
        server --> r_post
        r_icon & r_post --> limit
    end

    subgraph tools ["Tools"]
        icon["icon_me/run.py<br/>icon agent"]
        post["post_me/run.py<br/>post agent"]
        visuals["post_me/visuals.py<br/>templates and accessories"]
        directus["post_me/directus.py<br/>reads a post"]
        post --> visuals
        post --> directus
    end

    subgraph core ["core/  (shared)"]
        agent["agent.py<br/>tool-calling loop"]
        images["images.py<br/>image generation and checks"]
        models["models.py<br/>Gemini models"]
        quota["quota.py<br/>daily limits"]
        runs["runs.py<br/>meta.json records"]
    end

    cli(["nopitools-assets<br/>assets/cli.py"]) --> visuals

    r_icon --> icon
    r_post --> post
    limit --> quota
    r_icon & r_post --> runs
    server --> models
    r_post --> directus
    icon & post --> agent
    icon & post --> images

    models --> gemini[(Gemini)]
    images --> gemini
    quota --> redis[(Redis)]
    directus --> dmcp[(Directus MCP)]
    visuals --> files[("templates/")]
    runs --> out[("output/")]
```

| Where | What it holds | Knows about HTTP? |
|---|---|---|
| `api/` | Middleware, one router per tool (with its own request checks, like Post me's Directus loader), the daily limit as seen from HTTP: reserving units for the caller and finding their IP (`rate_limit.py`), building the app with its Gemini models and mapping errors to status codes (`server.py`) | Yes, only here |
| `icon_me/`, `post_me/` | Each tool's agent and the files it reads | No |
| `core/` | Agent loop, image helpers, Gemini models, daily quota, run records | No |
| `assets/` | The `nopitools-assets` command for adding images to `templates/` | No |
| `config.py` | Settings from `.env`, read by everything | No |

Adding a tool means a package next to `icon_me/` and a router in `api/`, included in `server.py`.

### Every request

Checks run cheapest first, and nothing is spent until everything that can fail for free has passed.

```mermaid
flowchart LR
    A[Request] --> B{Client secret?}
    B -- wrong --> X1[403]
    B -- ok --> C{Valid input,<br/>templates and setup?}
    C -- no --> X2[422 / 500<br/>no units used]
    C -- yes --> D{Daily limits<br/>in Redis}
    D -- over --> X3[429]
    D -- ok --> E[Reserve units] --> F[Run the agent] --> G{Every file<br/>produced?}
    G -- no --> X4[502]
    G -- yes --> H[Save meta.json<br/>and reply]
```

### Post me

```mermaid
flowchart TD
    subgraph once [Once, when adding an image]
        L1[nopitools-assets] --> L2[Optimize: 384 px PNG<br/>or 768 px WEBP]
        L2 --> L3[Gemini drafts a label,<br/>or a template's instructions<br/>you can edit them]
    end
    subgraph run [Every run: the agent]
        S1[read_post<br/>from Directus via MCP] --> S2[read_linkedin_template]
        S2 --> S3[save_draft]
        S3 --> S4[choose_visuals<br/>reads labels only:<br/>extra accessories, up to 3 in total<br/>with the template's required ones]
        S4 -- refused, with the reason --> S4
        S4 --> S5[generate_infographic<br/>loads only the chosen images]
    end
    L3 -. labels .-> S4
    T[request: template] -. instructions + image<br/>+ required accessories .-> S4
    S5 --> O[linkedin.md + infographic.png]
```

The model decides what to write and which visuals fit; the tools enforce the rules: the post ID is fixed, the choice is checked against the catalog and `MAX_ACCESSORIES`, and the infographic is generated at most once.

### Icon me

```mermaid
flowchart LR
    V[Variations] --> A[Agent writes one prompt<br/>per variation]
    A --> T[generate_icon<br/>each index once]
    R[icon-references/<br/>all images] --> T
    T --> O[icon-1.png, icon-2.png …]
```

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
uv run uvicorn nopitools.api:app --no-proxy-headers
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

## Templates

### Start from the examples

`examples/templates/` is a complete set for a fictional blogger, with placeholder images:

```bash
cp -r examples/templates templates
```

Then replace them with your own: your voice in `linkedin.md`, your brand in `infographic/instructions.md`, a layout per template in `infographic/templates/`, and your own images. The example images are simple placeholders.

### What goes where

Everything both tools use lives in `templates/` (ignored by git):

```
templates/
├── icon-references/          Icon me: images of your character (all are sent every time)
├── linkedin.md               Post me: guide for the LinkedIn text
└── infographic/
    ├── instructions.md       rules for every infographic: tone, brand, canvas, content
    ├── templates/            one folder per template the request can pick:
    │   └── <name>/             reference.webp  an example infographic
    │                           instructions.md how this one is built and where its accessories go
    └── accessories/          images the infographic may use: faces, logo, illustration…
                              each with a label (<name>.png + <name>.md)
```

### Instructions, templates and accessories

The infographic's instructions come in two levels:

- `infographic/instructions.md`: what every infographic shares (tone, brand, canvas, content rules).
- `infographic/templates/<name>/instructions.md`: how one template is built, part by part, and where its accessories go. Its front matter has a one-line `summary` for clients, and the accessories it can't do without:

```
---
summary: Like plain, plus a big illustration of the author top right.
requires: [pointing]
---
## Layout, from top to bottom
1. Kicker ...
```

Each accessory has a label next to it, describing what it is and when to use it:

```
Small winking face. Right after the headline's last word, for playful posts.
```

Post me works in three steps:

1. **Labelling, once:** when you add an image, Gemini drafts an accessory's label, or a first version of a template's instructions. Edit them.
2. **Choosing, each run:** the request names the template, which brings its instructions and required accessories. The agent reads the accessories' labels (text, no images) and may add others that fit the post, up to `MAX_ACCESSORIES` in total (default 3). Code checks the choice.
3. **Generating:** the image model gets both sets of instructions word for word, the template's example image, and the accessories in use, each with its label.

### Adding images

The `nopitools-assets` command resizes and compresses each image, saves it in the right place, and labels it:

```bash
uv run nopitools-assets icon question.png --name question        # Icon me reference
uv run nopitools-assets accessory wink.png --name wink            # label drafted by Gemini
uv run nopitools-assets accessory me.png --name pointing \
  --description "Big illustration of the author. Top-right, about 20% of the width."
uv run nopitools-assets template example.png --name plain --summary "Cards and a footer link"
uv run nopitools-assets template example-big.png --name with-illustration --requires pointing
uv run nopitools-assets label accessory wink                     # redraft a label
```

It accepts PNG, JPEG, WEBP, and SVG on macOS. It refuses to replace an existing image unless you pass `--force`. Drafting a label uses `GEMINI_API_KEY` and `TEXT_MODEL` from `.env`; pass `--description` to write it yourself.

With Claude Code, the `add-asset` skill (`.claude/skills/add-asset/`) does this for you: share the images or text templates and it works out where each goes.

### Keeping them small

Every image sent costs tokens. Per Gemini's docs, an image up to 384×384 costs the minimum, and bigger ones are split into 768×768 tiles. So the command keeps accessories and icon references at up to 384 px (256-colour PNG, transparency kept) and template images at 768 px (WEBP).

Every template is checked before any of your daily limit is used. A missing, broken or unlabelled one gets `500` naming the file.

Generated images use the proportion in `IMAGE_ASPECT_RATIO` (default `1:1`).

`OUTPUT_DIR` defaults to `output` relative to `DATA_DIR`. You can also set an absolute path. Both endpoints use this directory for new files and run history.

Orca's worktree setup links `templates/` and `output/` to the primary checkout so worktrees share references and generated files. The setup leaves existing directories in place to preserve local data.

## Icon me

Describe each variation you want. Your images in `templates/icon-references/` are always sent as the reference, so there's nothing to upload. Each variation becomes one icon and uses 1 unit of your daily limit.

Set `IMAGE_MODEL=gemini-nano-banana-3` for Icon me. The endpoint requests PNGs with native alpha transparency from Gemini and rejects images without a visible icon on a transparent background.

```bash
curl -X POST http://localhost:8000/icon-me \
  -H "X-Client-Secret: $CLIENT_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"variations": ["waving", "holding a laptop"]}'
```

Reply:

```json
{"files": ["output/icon-me/<run-id>/icon-1.png", "output/icon-me/<run-id>/icon-2.png"]}
```

- Each variation can be up to `MAX_VARIATION_CHARS` characters (300 by default).
- The most variations per request is `min(AGENT_TOOL_CALL_LIMIT, AGENT_MODEL_CALL_LIMIT - 1)`: 9 with the defaults.
- If any icon can't be generated (for example the model refuses), you get `502` and the units are still used.

## Post me

Reads one post from your Directus through its MCP server and makes:

- a LinkedIn draft, following `templates/linkedin.md`
- an infographic summarising the post, following `templates/infographic/`

It uses 2 units of your daily limit.

```bash
curl -X POST http://localhost:8000/post-me \
  -H "X-Client-Secret: $CLIENT_SECRET" \
  -H "Content-Type: application/json" \
  -d '{"post_id": "42", "template": "plain"}'
```

`template` is required: the infographic template to follow (see `GET /post-me/assets`). Its instructions and the accessories it requires are always included; the agent may add others that fit the post.

Reply:

```json
{
  "draft": "…the LinkedIn text…",
  "draft_file": "output/post-me/<run-id>/linkedin.md",
  "infographic_file": "output/post-me/<run-id>/infographic.png"
}
```

The reply and the run's `meta.json` also say which template and accessories were used. The image model receives only those images, each with its label, plus both sets of instructions word for word.

Setup:

1. In Directus, create a user whose role can only **read** your posts collection, and generate a token for it. Directus's MCP tools can also create, update and delete, so this read-only user is what keeps your content safe.
2. Set `DIRECTUS_MCP_URL` (for example `http://localhost:8055/mcp`), `DIRECTUS_TOKEN` and `DIRECTUS_POSTS_COLLECTION` in `.env`.

Responses: `422` if `template` is missing or unknown, or the body has a field it doesn't take (no units used), `404` if the post doesn't exist (or the token can't read it), `500` if a file is missing or a template requires an accessory that doesn't exist (no units used), `502` if Directus can't be reached or the draft or infographic wasn't produced.

Always proofread the infographic: image models can misspell words.

## Listing what you've generated

```bash
curl -H "X-Client-Secret: $CLIENT_SECRET" "http://localhost:8000/icon-me?limit=20"
curl -H "X-Client-Secret: $CLIENT_SECRET" http://localhost:8000/post-me
```

Both return finished runs, newest first. `limit` is 1 to 200 (default 50). Listing doesn't use your daily limit.

```json
{"runs": [{"run_id": "…", "created_at": "2026-12-08T15:04:05+00:00",
           "variations": ["waving"], "files": ["output/icon-me/…/icon-1.png"]}]}
```

Post me runs have `post_id`, `draft_file` and `infographic_file` instead of `variations` and `files`.

Each finished run writes a `meta.json` in its output folder; failed runs don't, so they aren't listed.

## Listing the infographic assets

```bash
curl -H "X-Client-Secret: $CLIENT_SECRET" http://localhost:8000/post-me/assets
```

Returns what Post me can use for the infographic: the general instructions, the templates (summary, instructions, required accessories and example image) and the accessories (label and image). Images come as data URLs, ready for `<img src>`. Pass a template's name as `template`. It doesn't use your daily limit.

```json
{"instructions": "…instructions.md…",
 "templates": [{"name": "with-illustration", "summary": "…", "requires": ["pointing"],
                "instructions": "…", "image": "data:image/webp;base64,…"}],
 "accessories": [{"name": "pointing", "description": "…", "image": "data:image/png;base64,…"}]}
```

## Logs

Warnings print to the terminal running the server, prefixed `nopitools`. They show the real cause behind a vague response, for example the exact Directus error behind a `404`, or the text an image model sent instead of an image. Logs never include post content.

## Private folders

`templates/` and `output/` are ignored by git, and the app creates them when it starts. Your templates, images and generated files stay on your machine.

## Tests

```bash
uv run pytest
```

Tests use fake models and a fake Redis, so they cost nothing and need no network.

## Learning journal

`docs/journal/` has one entry per build step: what we did, why, and what we learned. It's raw material for a blog post.
