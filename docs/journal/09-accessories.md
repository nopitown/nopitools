# 09 · Accessories: label first, choose, then load

## The problem

The infographic had two hard-coded special cases: "faces" and "the illustration". That was my setup. Someone else might have a logo, a mascot with poses, product photos, or nothing.

## The idea: three steps

1. **Label once.** Every image the infographic may use is an *accessory* with a short label next to it: what it shows, where it goes, when it fits. When you add one, Gemini looks at the image once and drafts the label; you can edit it.
2. **Choose each time, with text only.** Before generating, the agent reads the catalog of labels (no images) and calls `choose_visuals`: one example layout and up to `MAX_ACCESSORIES` accessories (3 by default).
3. **Load only what was chosen.** Only then are those image files read and sent to the image model, each with its label.

The example infographics (references) work the same way, so "a version of the example with the big illustration" is no longer a special file: it's just another labelled reference the agent can pick.

## Why this shape

- **Cheaper.** Choosing costs a few hundred tokens of text. Sending every face "just in case" would cost an image's worth of tokens each.
- **Flexible.** No folder names or kinds in the code: anything with a label is a candidate.
- **Visible.** The choice is saved in each run's `meta.json` and returned in the reply, so I can see what the agent picked.

The selection is its own tool call, separate from generating. That costs one more model call, but makes the decision an explicit step I can inspect, and it lets code check the choice before any image is loaded.

## Rules in code, again

`choose_visuals` refuses, with the reason, a choice that:

- names something that doesn't exist
- lists an accessory twice
- goes over the maximum
- uses an accessory labelled `only_on_request` that the request didn't ask for

A refused choice can be corrected; nothing is spent until `generate_infographic`. Accessories the request asks for (`"use": [...]`) are always included and count towards the maximum.

## Labels are pre-work, not per-run work

Labelling with a vision model costs a little, once per image, when it's added. Each run only reads text files. That split, expensive understanding once and cheap decisions often, felt like the right pattern for any "pick the right asset" problem.
