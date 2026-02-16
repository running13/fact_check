from google import genai
from google.genai import types
from abc import ABC, abstractmethod
from typing import AsyncGenerator

# Accepts either a plain string or a list of Parts (text + images, etc.)
ContentType = str | list[types.Part]


def build_multimodal_contents(text: str, images: list[bytes]) -> ContentType:
    """Build multimodal contents from text and image bytes.

    Returns a plain string when no images are provided, or a list of Parts
    when images are present.
    """
    if not images:
        return text
    parts: list[types.Part] = []
    for img in images:
        parts.append(types.Part.from_bytes(data=img, mime_type="image/jpeg"))
    if text:
        parts.append(types.Part.from_text(text=text))
    return parts


class LLMService(ABC):
    @abstractmethod
    async def stream_response(self, contents: ContentType) -> AsyncGenerator[str, None]:
        pass

    @abstractmethod
    async def get_response(self, contents: ContentType) -> str:
        pass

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
        response = await self.client.aio.models.generate_content(
            model=self.model_name,
            contents=contents,
            config=self.config
        )
        return self._add_citations(response)
