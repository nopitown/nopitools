---
name: add-asset
description: Use when the user shares images or text templates for Nopitools (icon references, infographic accessories such as faces, logos or illustrations, example infographics for templates, a LinkedIn guide, or infographic instructions) and wants them added to templates/. Optimizes and labels every image with the project's nopitools-assets command so it costs as few tokens and bytes as possible.
---

# Add an asset to templates/

`templates/` holds the user's private material. It is ignored by git: never commit it,
never copy its contents into tracked files, and never quote it in docs or commit messages.

## 1. Work out what each file is

| The user shares | Kind | Ends up in |
|---|---|---|
| A picture of the character for Icon me | `icon` | `templates/icon-references/<name>.png` |
| Something an infographic may include: a face, mascot, logo, illustration | `accessory` | `templates/infographic/accessories/<name>.png` + label |
| A finished infographic to use as a template | `template` | `templates/infographic/templates/<name>/reference.webp` + `instructions.md` |
| A guide for the LinkedIn text | text | `templates/linkedin.md` |
| Rules for every infographic: tone, brand, canvas, content | text | `templates/infographic/instructions.md` |
| How one template is built, part by part | text | that template's `instructions.md` (`--description`) |

If it isn't clear which kind a file is, ask before adding it. Name files after what
they show (`wink`, `logo`, `pointing`, `with-illustration`), in lowercase.

For a template, ask whether it needs particular accessories (for example, a layout
drawn around a large illustration needs that illustration). If so, add `--requires <name>`
for each; add those accessories first, since a template can only require ones that exist.
Add a one-line `--summary`: clients show it when the user picks a template.

Keep the two levels of instructions apart: what every infographic shares goes in the
root `instructions.md`; the layout, part by part, and where accessories go belong to
each template.

## 2. Add images with the command

```bash
uv run nopitools-assets <icon|accessory|template> <path-to-file> --name <name> [--description "..."] [--summary "..."] [--requires <accessory>]
```

It resizes, compresses and saves the image (PNG, JPEG, WEBP, or SVG on macOS), and prints
the size before and after. For an accessory it also writes the label, and for a
template its instructions: drafted by Gemini from the image, or the `--description` given. If the user already
said what the image is for and when to use it, pass that as `--description` instead of
spending a Gemini call.

If the image already exists the command stops and says so: ask the user before
rerunning with `--force`. Never resize images by hand; the command applies the same
rules every time.

Pasted images arrive as files in the session's attachments folder; pass that path.

## 3. Check the labels and instructions

The agent chooses extra accessories by their labels alone, and the image model gets each
label with its image, so a label must say what the image shows, where it goes and when
it fits. A template's drafted instructions are a first version: check the parts, how much
text each holds and where the accessories sit. Show the user each one and offer to adjust
it with `uv run nopitools-assets label <accessory|template> <name> --description "..."`,
or by editing the file.

## 4. Save text templates

Write them as given, then read them for instructions meant for a chat conversation:
waiting for approval, how to deliver messages, escaping characters, file paths or
scripts from another workflow. The agents ignore those, but every `instructions.md` is also sent
word for word to the image model, so point them out and offer to remove them.

## 5. Check and report

- Look at each optimized image to confirm it still looks right.
- Run `uv run pytest -q`.
- Tell the user what was added where, with the sizes and labels the command printed.
