import asyncio
import base64
import logging

from google import genai
from google.genai import types
from openai import AsyncOpenAI
from abc import ABC, abstractmethod
from typing import AsyncGenerator

logger = logging.getLogger(__name__)

# Accepts either a plain string or a list (provider-specific multimodal parts)
ContentType = str | list


class LLMService(ABC):
    @abstractmethod
    async def stream_response(self, contents: ContentType) -> AsyncGenerator[str, None]:
        pass

    @abstractmethod
    async def get_response(self, contents: ContentType) -> str:
        pass

    def build_multimodal(self, text: str, images: list[bytes]) -> ContentType:
        """Build multimodal contents from text and image bytes.

        Returns a plain string when no images are provided.
        Subclasses override for provider-specific formats.
        """
        if not images:
            return text
        return text


def build_multimodal_contents(text: str, images: list[bytes]) -> ContentType:
    """Deprecated: use llm_service.build_multimodal() instead.

    Kept for backward compatibility — returns Gemini format.
    """
    if not images:
        return text
    parts: list[types.Part] = []
    for img in images:
        parts.append(types.Part.from_bytes(data=img, mime_type="image/jpeg"))
    if text:
        parts.append(types.Part.from_text(text=text))
    return parts


class GeminiService(LLMService):
    def __init__(self, api_key: str, model_name: str, base_url: str | None = None):
        if base_url:
            self.client = genai.Client(api_key=api_key, http_options={'base_url': base_url})
        else:
            self.client = genai.Client(api_key=api_key)
        self.model_name = model_name

        self.grounding_tool = types.Tool(
            google_search=types.GoogleSearch()
        )
        self.config = types.GenerateContentConfig(
            tools=[self.grounding_tool]
        )

    def build_multimodal(self, text: str, images: list[bytes]) -> ContentType:
        if not images:
            return text
        parts: list[types.Part] = []
        for img in images:
            parts.append(types.Part.from_bytes(data=img, mime_type="image/jpeg"))
        if text:
            parts.append(types.Part.from_text(text=text))
        return parts

    def _add_citations(self, response) -> str:
        if not response.candidates or not response.candidates[0].grounding_metadata:
            return response.text

        text = response.text
        metadata = response.candidates[0].grounding_metadata

        if not metadata.grounding_chunks:
            return text

        text += "\n\n**Sources:**\n"

        for i, chunk in enumerate(metadata.grounding_chunks):
            uri = None
            title = None
            web = chunk.web
            if web:
                if hasattr(web, 'uri'):
                    uri = web.uri
                    title = web.title if hasattr(web, 'title') else None
                elif isinstance(web, dict):
                    uri = web.get('uri')
                    title = web.get('title')

            if uri:
                if not title:
                    title = uri
                text += f"- [{i + 1}] [{title}]({uri})\n"

        return text

    async def stream_response(self, contents: ContentType) -> AsyncGenerator[str, None]:
        logger.info("Gemini stream_response: model=%s", self.model_name)
        response = await self.client.aio.models.generate_content_stream(
            model=self.model_name,
            contents=contents,
            config=self.config
        )

        grounding_metadata = None

        async for chunk in response:
            if chunk.text:
                yield chunk.text

            if chunk.candidates and chunk.candidates[0].grounding_metadata:
                gm = chunk.candidates[0].grounding_metadata
                if gm.grounding_chunks:
                    grounding_metadata = gm

        if grounding_metadata and grounding_metadata.grounding_chunks:
            yield "\n\n**Sources:**\n"
            for i, chunk in enumerate(grounding_metadata.grounding_chunks):
                uri = None
                title = None
                web = chunk.web
                if web:
                    if hasattr(web, 'uri'):
                        uri = web.uri
                        title = web.title if hasattr(web, 'title') else None
                    elif isinstance(web, dict):
                        uri = web.get('uri')
                        title = web.get('title')

                if uri:
                    if not title:
                        title = uri
                    yield f"- [{i + 1}] [{title}]({uri})\n"

    async def get_response(self, contents: ContentType) -> str:
        logger.info("Gemini get_response: model=%s", self.model_name)
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=contents,
            config=self.config
        )
        return self._add_citations(response)


class OpenAIService(LLMService):
    def __init__(self, api_key: str, model_name: str, base_url: str | None = None):
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url or None)
        self.model_name = model_name

    def build_multimodal(self, text: str, images: list[bytes]) -> ContentType:
        if not images:
            return text
        content: list[dict] = []
        for img in images:
            b64 = base64.b64encode(img).decode("utf-8")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            })
        if text:
            content.append({"type": "text", "text": text})
        return content

    def _build_messages(self, contents: ContentType) -> list[dict]:
        if isinstance(contents, str):
            return [{"role": "user", "content": contents}]
        # list — multimodal content parts
        return [{"role": "user", "content": contents}]

    async def get_response(self, contents: ContentType) -> str:
        messages = self._build_messages(contents)
        logger.info("OpenAI get_response: model=%s", self.model_name)
        response = await self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
        )
        return response.choices[0].message.content or ""

    async def stream_response(self, contents: ContentType) -> AsyncGenerator[str, None]:
        messages = self._build_messages(contents)
        logger.info("OpenAI stream_response: model=%s", self.model_name)
        stream = await self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta if chunk.choices else None
            if delta and delta.content:
                yield delta.content


class RetryLLMService(LLMService):
    """Primary + optional fallback with 3s delay retry."""

    def __init__(self, primary: LLMService, fallback: LLMService | None = None):
        self.primary = primary
        self.fallback = fallback

    def build_multimodal(self, text: str, images: list[bytes]) -> ContentType:
        return self.primary.build_multimodal(text, images)

    async def get_response(self, contents: ContentType) -> str:
        try:
            return await self.primary.get_response(contents)
        except Exception as e:
            logger.exception("Primary LLM failed in get_response: %s", e)
            if not self.fallback:
                raise
            await asyncio.sleep(3)
            logger.info("Retrying with fallback model...")
            return await self.fallback.get_response(contents)

    async def stream_response(self, contents: ContentType) -> AsyncGenerator[str, None]:
        try:
            async for chunk in self.primary.stream_response(contents):
                yield chunk
        except Exception as e:
            logger.exception("Primary LLM failed in stream_response: %s", e)
            if not self.fallback:
                raise
            await asyncio.sleep(3)
            logger.info("Retrying with fallback model...")
            yield "\n\n[Retrying with fallback model...]\n\n"
            async for chunk in self.fallback.stream_response(contents):
                yield chunk
