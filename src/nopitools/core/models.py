"""Gemini models, named in `.env`."""

from langchain_google_genai import ChatGoogleGenerativeAI, Modality

from ..config import Settings


def text_model(settings: Settings) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(model=settings.text_model, google_api_key=settings.gemini_api_key)


def image_model(settings: Settings) -> ChatGoogleGenerativeAI:
    # Image models must be asked for an image in their reply.
    return ChatGoogleGenerativeAI(
        model=settings.image_model,
        google_api_key=settings.gemini_api_key,
        response_modalities=[Modality.TEXT, Modality.IMAGE],
        image_config={"aspect_ratio": settings.image_aspect_ratio},
    )
