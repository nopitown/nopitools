# Infographic accessories design

Date: 2026-12-08. Status: approved.

## Intent

Faces and the big illustration were hard-coded special cases of one person's setup. Replace them with **accessories**: any labelled images an infographic may use, chosen per infographic before anything is generated. Same for the example infographics (references).

## Flow

1. **Labelling (once, when adding).** `nopitools-assets accessory <file>` optimizes the image and writes a label next to it. Gemini drafts the label from the image; the user can edit it, or pass `--description` to write it themselves.
2. **Selection (each run, text only).** The agent sees the catalog of names and labels and calls `choose_visuals(reference, accessories)`. Code checks: names exist, at most `MAX_ACCESSORIES` (default 3), `only_on_request` accessories only when the request asked for them.
3. **Generation.** Only then are the chosen images read and sent with the prompt.

## Files

```
templates/infographic/
├── template.md
├── references/      <name>.webp + <name>.md   (at least one)
└── accessories/     <name>.png  + <name>.md   (any number, including none)
```

A label is Markdown with an optional header:

```
---
only_on_request: true
---
Large illustration of the author pointing down. Top-right, about 20% of the width.
```

## Request

`POST /post-me {"post_id": "42", "use": ["pointing"]}`. Names in `use` must exist (else 422, no units used). They are always included and count towards the maximum. This replaces `"illustration": true`.

## Rules enforced in code

- Every image has a label; a missing label is a setup error (500, no units used).
- `generate_infographic` refuses until visuals are chosen; choosing again before generating is allowed.
- The choice is saved in the run's `meta.json`.

## Not changing

Icon me keeps sending every image in `icon-references/`.

## Approaches considered

- Groups with fixed modes (`always` / `optional` / `on-request`): rejected in favour of per-image labels plus a selection step, which is more flexible and sends fewer images.
- One YAML file for all labels: rejected; a label next to each image is harder to get out of sync.
