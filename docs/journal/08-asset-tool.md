# 08 · A tool for adding assets, and a skill that uses it

## The problem

Every time I shared a new face or example infographic, it had to be resized, compressed and put in the right folder. I did it by hand a few times, with slightly different settings each time. That's exactly the kind of work that should be a command.

## What we did

- **`nopitools-assets`**, a command in the project. It takes a file and its kind (`face`, `icon`, `illustration`, `reference`) and applies fixed rules:
  - drawings: at most 384 px, 256-colour PNG, transparency kept
  - the example infographic: 768 px WEBP at quality 90
  - SVGs are converted first (with macOS Quick Look)
  - it prints the size before and after, and won't overwrite a file without `--force`
- **An `add-asset` skill for Claude Code**, in `.claude/skills/`. When I share images, it works out what each one is, asks if unsure, and runs the command. For text templates, it points out instructions meant for a chat conversation.

## Why a command *and* a skill

The skill decides *what* a file is; the command decides *how* it's processed. Keeping the rules in tested code means the result is the same whether I run it, Claude runs it, or someone who cloned the repo runs it. A skill that resized images itself would be one more place for the rules to drift.

Same lesson as the agents' tools: let the model make the judgement call, and keep the rules in code.

## Small decisions

- **Replacing a reference removes its other formats.** If `reference.png` exists and I add a new reference, it's saved as `reference.webp` and the old PNG is deleted. Otherwise two references would compete and the code would pick whichever it finds first.
- **Names are checked** (lowercase letters, numbers, `-` and `_`), so a name can't point outside the templates folder.
- **Small images aren't enlarged.** Upscaling adds pixels, not detail.

## Results on my own files

| File | Before | After |
|---|---|---|
| A face, as SVG | 446 KB | 13 KB |
| The example infographic | 439 KB | 68 KB |
| The illustration | 284 KB | 24 KB |
