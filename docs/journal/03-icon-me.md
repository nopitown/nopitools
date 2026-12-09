# 03 · Icon me, and my first agent

## What we did

`POST /icon-me` takes an illustration and a list of variations ("waving", "holding a laptop") and returns one icon per variation, saved in `output/icon-me/<run-id>/`.

Inside, a LangChain agent does the work:

1. The **text model** (Gemini) reads the list and, for each variation, writes an image prompt.
2. It calls a tool, `generate_icon(variation_index, prompt)`.
3. The tool sends the prompt and the reference illustration to the **image model** (Nano Banana) and saves the PNG.
4. When all are done, the agent replies with a summary and the API returns the file paths.

## What an agent actually is

`create_agent` builds a loop: call the model → if it asked for tools, run them and feed the results back → call the model again → stop when it answers without asking for a tool. The model decides *which* tool to call and *with what*. My code decides *what tools exist* and *what each one is allowed to do*.

That split was the main lesson: **put the rules in the tools, not in the prompt.** The prompt says "call `generate_icon` once per variation", but a model can ignore that. So the tool itself refuses an index that wasn't paid for, or one already attempted. Even a confused or manipulated agent can't spend more images than the request reserved.

## Caps on the loop

An agent loop could, in theory, go on forever. Two pieces of LangChain middleware stop it:

- `ModelCallLimitMiddleware`: most text-model calls per request (`AGENT_MODEL_CALL_LIMIT`).
- `ToolCallLimitMiddleware`: most tool calls per request (`AGENT_TOOL_CALL_LIMIT`).

Both are set to raise an error, which the API turns into `502`. LangGraph, which runs the loop underneath, also has its own step limit (`recursion_limit`); I set it above ours so our limits are the ones that trigger.

Those caps also set the most variations per request: each icon needs a tool call and a model call, plus one last model call for the summary. With both at 10, that's 9.

## Failure is checked by results, not by the agent's word

After the agent finishes, the code checks that every expected file exists. If one is missing, the whole request fails with `502`, even if the agent cheerfully said "all done". An image model can refuse (a safety filter, for example) and reply with text only; the tool reports that to the agent, and the final check catches it.

## Validate before spending

Everything is checked before the daily units are reserved: variations aren't blank, there aren't too many, the file isn't too large, and it really is a PNG, JPEG or WEBP (Pillow opens it, the file name and declared type are ignored). A bad request costs nothing.

The upload is saved as `input/<run-id>.<ext>`, never with its uploaded name, so a name like `../../something` can't write outside the folder.

## How Gemini returns images

Through `langchain-google-genai`, the image model's reply is a list of blocks, and the picture arrives as an `image_url` block with a base64 `data:` URL. Image models also have to be asked for images explicitly: `response_modalities=[TEXT, IMAGE]`. Every generated image is re-saved as PNG with Pillow, which also proves the bytes really are an image.

## Testing without spending money

Tests use fake models: one plays the agent's text model with a scripted list of tool calls; the other plays the image model and returns a tiny PNG, or text only to simulate a refusal. This made it easy to test the awkward cases: the agent asking for the same icon twice, asking for an index that doesn't exist, never calling the tool, or looping forever.

## Still to do

The real check against Gemini hasn't run yet: it needs my API key in `.env`. If the reply comes back shaped differently from what the library code suggests, `images.py` is the one place to adjust.
