# 07 · Fixed reference images, and paying attention to image tokens

## What changed

Up to now Icon me needed an illustration uploaded with every request, and Post me used one template image. Once I put in my real material, I changed how both work:

- **Icon me** always uses the images in `templates/icon-references/`, so a request is just the list of variations. There's no upload, so the upload size limit and the `input/` folder are gone too.
- **Post me** has a template folder: a text description, a reference infographic, an optional big illustration, and several cartoon faces with different expressions.

## The agent picks the face

There are six faces (waving, wink, laughing, smiling, surprised, angry). Sending all six with every infographic would cost tokens for nothing, so the `generate_infographic` tool takes a `face` argument. The agent reads the post, picks the expression that fits the headline, and only that face is sent to the image model.

If the agent names a face that doesn't exist, the tool refuses *without* using up its one attempt, so the agent can correct itself. That's a small design choice I liked: a mistake that costs nothing should be cheap to fix.

## The big illustration is a request option, not the agent's call

My template says: big illustration only when I ask for it. So it's `"illustration": true` in the request, not something the agent decides. When the rule is "only when the human says so", the human should be the one switching it on.

## Labelling the images

The image model gets several images at once. Each is preceded by a short note: "layout and style reference", "the small face to place after the headline", "large illustration". Without labels, the model would have to guess which image is the layout and which is the character.

## How big should a reference image be?

Every image sent to Gemini costs tokens. Per Gemini's docs, an image up to 384×384 costs a fixed minimum, and bigger ones are split into 768×768 tiles that each cost about the same. Two consequences:

- Shrinking a face below 384 px doesn't save anything. I first resized the faces to 200×200, then moved to 384 for more detail at the same cost.
- The infographic reference is mostly text and needs to stay readable, so it's 768×768: one tile.

I haven't measured this against my real model yet. It's worth checking the token count in the first real responses.

## Pixels vs bytes

Tokens depend on an image's pixel size, not its file size. But file size still matters: every reference is uploaded with every image request. So, separately:

- The cartoon faces and the illustration have flat colours and transparency, so a 256-colour PNG looks the same and went from about 100 KB to about 12 KB each.
- The reference infographic has no transparency and lots of text, so WEBP at quality 90 kept the text sharp and went from 426 KB to 73 KB.

All templates together went from about 1.3 MB to 224 KB.

## Proportion

The template says always 1:1 (4:5 looked cut off on LinkedIn mobile). Gemini's image models take an aspect ratio, so it's now a setting, `IMAGE_ASPECT_RATIO`, defaulting to `1:1`.

## Templates written for something else

Both of my templates were written for a chat assistant: they mention HTML files, a render script, waiting for my approval, and escaping characters in chat. The agent's instructions say to keep the parts about structure, voice and look, and ignore the rest. That let me reuse the guides I already had instead of maintaining a second copy.
