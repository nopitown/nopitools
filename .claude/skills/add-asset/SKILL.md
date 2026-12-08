---
name: add-asset
description: Use when the user shares images or text templates for Nopitools (icon references, infographic accessories such as faces, logos or illustrations, example infographics, a LinkedIn guide or an infographic description) and wants them added to templates/. Optimizes and labels every image with the project's nopitools-assets command so it costs as few tokens and bytes as possible.
---

# Add an asset to templates/

`templates/` holds the user's private material. It is ignored by git: never commit it,
never copy its contents into tracked files, and never quote it in docs or commit messages.

## 1. Work out what each file is

| The user shares | Kind | Ends up in |
|---|---|---|
| A picture of the character for Icon me | `icon` | `templates/icon-references/<name>.png` |
| Something an infographic may include: a face, mascot, logo, illustration | `accessory` | `templates/infographic/accessories/<name>.png` + label |
| A finished infographic to use as a layout example | `reference` | `templates/infographic/references/<name>.webp` + label |
| A guide for the LinkedIn text | text | `templates/linkedin.md` |
| A description of the infographic's layout and style | text | `templates/infographic/template.md` |

If it isn't clear which kind a file is, ask before adding it. Name files after what
they show (`wink`, `logo`, `pointing`, `with-illustration`), in lowercase.

Ask whether an accessory should only be used when a request asks for it (for example
a large illustration). If so, add `--on-request`.

## 2. Add images with the command

```bash
uv run nopitools-assets <icon|accessory|reference> <path-to-file> --name <name> [--on-request] [--description "..."]
```

It resizes, compresses and saves the image (PNG, JPEG, WEBP, or SVG on macOS), and prints
the size before and after. For accessories and references it also writes the label:
drafted by Gemini from the image, or the `--description` given. If the user already
said what the image is for and when to use it, pass that as `--description` instead of
spending a Gemini call.

If the image already exists the command stops and says so: ask the user before
rerunning with `--force`. Never resize images by hand; the command applies the same
rules every time.

Pasted images arrive as files in the session's attachments folder; pass that path.

## 3. Check the labels

The agent chooses accessories and references by their labels alone, so a label must say
what the image shows, where it goes and when it fits. Show the user each drafted label
and offer to adjust it with `uv run nopitools-assets label <kind> <name> --description "..."`.

## 4. Save text templates

Write them as given, then read them for instructions meant for a chat conversation:
waiting for approval, how to deliver messages, escaping characters, file paths or
scripts from another workflow. The agents ignore those, but `template.md` is also sent
word for word to the image model, so point them out and offer to remove them.

## 5. Check and report

- Look at each optimized image to confirm it still looks right.
- Run `uv run pytest -q`.
- Tell the user what was added where, with the sizes and labels the command printed.
