# 11 · Two levels of instructions

## The problem

`template.md` was meant to describe the infographic in general, but most of it described one layout: the parts from top to bottom, where the small face goes, where the big illustration goes "only when provided". Every new layout would have had to squeeze into that one file, with more "only when" rules.

## What changed

- **Root instructions.** `infographic/instructions.md` holds what every infographic shares: tone, brand, canvas, content rules.
- **Templates are folders.** `infographic/templates/<name>/` holds `reference.webp` (an example) and `instructions.md`: how this template is built, part by part, and where its accessories go. Its front matter has a one-line `summary` for clients and the accessories it `requires`.
- **The request picks a template.** `POST /post-me {"template": "with-illustration"}`. That one choice brings the template's instructions, its example image and its required accessories.
- **Both levels are sent word for word.** The image model gets the root instructions, then the template's, then the content. The agent sees the same two, so it fits the content to the chosen template's parts.

## Why this shape

General rules change rarely and apply everywhere; layouts come and go. Keeping them apart means adding a layout is adding a folder, with no edits to shared rules and no conditions like "only when provided". The template's instructions sit next to its example image, so the words and the picture describe the same thing.

The old layout (`template.md`, `references/`) is refused with a message saying where things moved, instead of being silently ignored.
