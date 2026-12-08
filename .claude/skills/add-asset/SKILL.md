---
name: add-asset
description: Use when the user shares images or text templates for Nopitools (cartoon faces, icon references, an illustration, an example infographic, a LinkedIn guide or an infographic description) and wants them added to templates/. Optimizes every image with the project's nopitools-assets command so it costs as few tokens and bytes as possible.
---

# Add an asset to templates/

`templates/` holds the user's private material. It is ignored by git: never commit it,
never copy its contents into tracked files, and never quote it in docs or commit messages.

## 1. Work out what each file is

| The user shares | Kind | Ends up in |
|---|---|---|
| A small cartoon face for the infographic headline | `face` | `templates/infographic/faces/<name>.png` |
| A picture of the character for Icon me | `icon` | `templates/icon-references/<name>.png` |
| The big illustration for infographics | `illustration` | `templates/infographic/illustration.png` |
| A finished infographic to use as the layout example | `reference` | `templates/infographic/reference.webp` |
| The same, but showing the big illustration | `reference --with-illustration` | `templates/infographic/reference-illustration.webp` |
| A guide for the LinkedIn text | text | `templates/linkedin.md` |
| A description of the infographic's layout and style | text | `templates/infographic/template.md` |

If it isn't clear which kind a file is, or whether a face is for the infographic or for
Icon me, ask before adding it. Name faces and icons after their expression
(`wink`, `surprised`), in lowercase.

## 2. Add images with the command

```bash
uv run nopitools-assets <kind> <path-to-file> [--name <name>] [--with-illustration]
```

It resizes, compresses and saves the image (PNG, JPEG, WEBP, or SVG on macOS), and prints
the size before and after. If the file already exists it stops and says so: ask the user
before rerunning with `--force`. Never resize images by hand; the command applies the
same rules every time.

Pasted images arrive as files in the session's attachments folder; pass that path.

## 3. Save text templates

Write them as given, then read them for instructions meant for a chat conversation:
waiting for approval, how to deliver messages, escaping characters, file paths or
scripts from another workflow. The agents ignore those, but text templates are also
sent word for word to the image model, so point them out and offer to remove them.

## 4. Check and report

- Look at each optimized image to confirm it still looks right.
- Run `uv run pytest -q`.
- Tell the user what was added where, with the sizes the command printed.
