# 05 · Hardening after the first review

Three gaps the review surfaced, which I decided to close.

## A length limit on each variation

Each variation's text goes into every text-model call the agent makes, and into an image prompt. Without a limit, 9 variations of 1 MB each would be a very expensive request. Now each one can be up to `MAX_VARIATION_CHARS` (300 by default), checked before any units are reserved.

Lesson: the daily limits count *outputs*, but the cost of each output also depends on how much text goes in. Both need a ceiling.

## Logs that tell look-alike errors apart

The API deliberately gives vague answers: a missing post, a wrong collection name and a token without access all come back as `404`. That's right for the caller, but it would make my first real run with Directus painful to debug.

Now the server prints warnings to the terminal with the real cause:

- the exact Directus error behind a `404`
- which tools the Directus MCP offers, if `items` is missing
- the text an image model sent back instead of an image (often a safety refusal)
- when an agent stops at its call cap

The caller sees the vague message; I see the detail. Post content never goes into the logs.

## The infographic template: an image plus a description

My infographic template is two things: an image showing the layout and style, and a text description of it (sections, colours, how much text each holds). The template image can be PNG, JPEG or WEBP, and its real type is read from the file instead of assumed from the name.

The description is used twice:

- **In the agent's instructions**, so it writes content that fits the layout.
- **Added to the image prompt in code**, word for word, so the image model always gets it even if the agent forgets to pass it on. Same principle as before: rules that must always apply go in code, not in the hope that the model follows the prompt.

All three template files are checked before units are reserved.

## Gotcha: `str.format` and user text

The first version inserted the description with Python's `.format()`. Any `{` or `}` in the description (say, "two columns {left, right}") would crash it. Now it's plain string concatenation, and the test description contains braces on purpose.
