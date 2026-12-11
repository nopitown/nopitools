"""Fake models so tests never call Gemini."""

import base64
import io
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from PIL import Image


def png_bytes(color: str = "red", size: int = 8) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (size, size), color).save(buf, "PNG")
    return buf.getvalue()


def call(name: str, call_id: str = "1", **args) -> AIMessage:
    """A model reply that asks to run one tool."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def done(text: str = "Done.") -> AIMessage:
    return AIMessage(content=text)


class FakeToolModel(GenericFakeChatModel):
    """Replies with a scripted list (or endless iterator) of messages."""

    received: list = []

    def __init__(self, responses, **kw):
        super().__init__(messages=iter(responses), **kw)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        self.received.append(messages)
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    @property
    def system_prompt(self) -> str:
        return next(m.content for m in self.received[0] if m.type == "system")


class FakeImageModel(BaseChatModel):
    """Answers with a PNG, or with text only (like a safety refusal)."""

    returns: str = "image"
    calls: int = 0
    prompts: list = []

    @property
    def _llm_type(self) -> str:
        return "fake-image"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        self.calls += 1
        self.prompts.append(messages)
        if self.returns in {"image", "opaque"}:
            if kwargs.get("image_config", {}).get("background") == "TRANSPARENT" and self.returns == "image":
                icon = Image.new("RGBA", (8, 8))
                icon.paste("blue", (2, 2, 6, 6))
                buf = io.BytesIO()
                icon.save(buf, "PNG")
                png = buf.getvalue()
            else:
                png = png_bytes("blue")
            url = "data:image/png;base64," + base64.b64encode(png).decode()
            content = [{"type": "text", "text": "Here you go"}, {"type": "image_url", "image_url": {"url": url}}]
        else:
            content = "I can't make that image."
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


class FakeLabelModel(BaseChatModel):
    """Plays the text model that drafts a label from an image."""

    reply: str = "Small winking face, playful."
    fail: bool = False
    received: list = []

    @property
    def _llm_type(self) -> str:
        return "fake-label"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        if self.fail:
            raise RuntimeError("quota exceeded")
        self.received.append(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self.reply))])


class FakeGemini:
    """The models `core.models` hands out in tests (see the autouse fixture in
    conftest.py). Set them before create_app, which builds them at startup."""

    text = None
    image = None

    @classmethod
    def use(cls, text, image=None):
        cls.text, cls.image = text, image or FakeImageModel()
        return cls.image
