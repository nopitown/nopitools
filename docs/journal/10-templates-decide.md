# 10 · The template decides what it needs

## What went wrong

I asked for an infographic "with the illustration" and got the plain layout. The request still sent the old `"illustration": true` flag, which had been replaced by `"use": ["pointing"]`. FastAPI ignored the unknown field without a word, so the agent never knew. And even with `pointing` requested, the rule "the illustration layout goes with the pointing accessory" was only a sentence in a label: nothing stopped the agent from picking the plain layout.

## What changed

- **Unknown fields are refused.** Both request bodies reject fields they don't take, with a `422` naming the field. A removed or misspelled option fails loudly.
- **The request names the layout.** `POST /post-me` takes a required `reference`. `GET /post-me/assets` lists the layouts (with images) so a client can show them and let the user pick.
- **A layout lists what it can't do without.** A reference's label can say `requires: [pointing]`. Those accessories are always sent with it, by code, and count towards `MAX_ACCESSORIES`.
- **The agent only adds extras.** `choose_visuals` now takes just the extra accessories that fit the post, or none.
- **`use` and `only_on_request` are gone.** Both existed to force or block accessories from outside the template. Now the template itself decides what's needed, so one choice (the layout) brings everything that has to be there.

## Why this shape

The pairing between a layout and its accessories is a fact about the layout, so it lives in the layout's label, written once. The user makes one choice they can see. The agent keeps the part that needs judgement: which faces fit this particular post.

Checks happen before any units are spent: an unknown reference is a `422`; a layout requiring an accessory that doesn't exist, or more than the maximum, is a `500` naming the file.
