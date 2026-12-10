"""LLM provider abstraction for Carolina AI Assistant."""

from abc import ABC, abstractmethod
from typing import AsyncIterator, Literal
from pydantic import BaseModel
import httpx

class LLMMessage(BaseModel):
    """Single message in a conversation."""
    role: Literal["system", "user", "assistant"]
    content: str

class LLMUsage(BaseModel):
    """Token usage statistics."""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

class LLMResponse(BaseModel):
    """Complete LLM response with usage stats."""
    content: str
    usage: LLMUsage = LLMUsage()
    model: str = ""
    provider: str = ""

class LLMProvider(ABC):
    """Abstract base class for LLM providers."""
    
    @abstractmethod
    async def chat(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.7,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        """Generate a complete response (non-streaming)."""
        pass
    
    @abstractmethod
    async def chat_stream(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        usage: dict | None = None,
    ) -> AsyncIterator[str]:
        """Stream response tokens as they are generated.

        When ``usage`` is a dict, providers fill it with the token usage
        reported by the API (best effort; zeros when unavailable).
        """
        pass
    
    @abstractmethod
    def available(self) -> bool:
        """Check if provider is configured and reachable."""
        pass


class OpenAIProvider(LLMProvider):
    """OpenAI-compatible provider (OpenAI, Ollama, freellmapi, LM Studio)."""
    
    def __init__(self, api_base: str, api_key: str, model: str):
        self.api_base = api_base.rstrip('/')
        self.model = model
        self.api_key = api_key
        self._client = None
    
    def _get_client(self):
        if self._client is None:
            import httpx
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client
    
    async def chat(self, messages: list[LLMMessage], temperature: float = 0.7, max_tokens: int = 2048) -> LLMResponse:
        client = self._get_client()
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "not-needed":
            headers["Authorization"] = f"Bearer {self.api_key}"
        
        resp = await client.post(f"{self.api_base}/chat/completions", json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        
        return LLMResponse(
            content=data["choices"][0]["message"]["content"],
            usage=LLMUsage(
                prompt_tokens=data.get("usage", {}).get("prompt_tokens", 0),
                completion_tokens=data.get("usage", {}).get("completion_tokens", 0),
                total_tokens=data.get("usage", {}).get("total_tokens", 0)
            ),
            model=data.get("model", self.model),
            provider="openai"
        )
    
    async def chat_stream(self, messages: list[LLMMessage], temperature: float = 0.7, max_tokens: int = 2048, usage: dict | None = None) -> AsyncIterator[str]:
        client = self._get_client()
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True}
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "not-needed":
            headers["Authorization"] = f"Bearer {self.api_key}"
        
        async with client.stream("POST", f"{self.api_base}/chat/completions", json=payload, headers=headers) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    import json
                    try:
                        data = json.loads(data_str)
                        if usage is not None and data.get("usage"):
                            usage.update(
                                prompt_tokens=data["usage"].get("prompt_tokens", 0),
                                completion_tokens=data["usage"].get("completion_tokens", 0),
                                total_tokens=data["usage"].get("total_tokens", 0),
                            )
                        if data.get("choices") and data["choices"][0].get("delta", {}).get("content"):
                            yield data["choices"][0]["delta"]["content"]
                    except json.JSONDecodeError:
                        continue
    
    def available(self) -> bool:
        return bool(self.api_key) or self.api_base.startswith("http://localhost")


class AnthropicProvider(LLMProvider):
    """Anthropic Claude provider."""
    
    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model
        self._client = None
    
    def _get_client(self):
        if self._client is None:
            import httpx
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client
    
    async def chat(self, messages: list[LLMMessage], temperature: float = 0.7, max_tokens: int = 2048) -> LLMResponse:
        client = self._get_client()
        
        system_msg = next((m.content for m in messages if m.role == "system"), None)
        user_messages = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        
        payload = {
            "model": self.model,
            "messages": user_messages,
            "max_tokens": max_tokens,
            "temperature": temperature
        }
        if system_msg:
            payload["system"] = system_msg
        
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01"
        }
        
        resp = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        
        return LLMResponse(
            content=data["content"][0]["text"],
            usage=LLMUsage(
                prompt_tokens=data.get("usage", {}).get("input_tokens", 0),
                completion_tokens=data.get("usage", {}).get("output_tokens", 0),
                total_tokens=data.get("usage", {}).get("input_tokens", 0) + data.get("usage", {}).get("output_tokens", 0)
            ),
            model=data.get("model", self.model),
            provider="anthropic"
        )
    
    async def chat_stream(self, messages: list[LLMMessage], temperature: float = 0.7, max_tokens: int = 2048, usage: dict | None = None) -> AsyncIterator[str]:
        client = self._get_client()
        
        system_msg = next((m.content for m in messages if m.role == "system"), None)
        user_messages = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        
        payload = {
            "model": self.model,
            "messages": user_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True
        }
        if system_msg:
            payload["system"] = system_msg
        
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01"
        }
        
        async with client.stream("POST", "https://api.anthropic.com/v1/messages", json=payload, headers=headers) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    import json
                    try:
                        data = json.loads(line[6:])
                        if usage is not None:
                            if data.get("type") == "message_start":
                                u = data.get("message", {}).get("usage", {})
                                usage["prompt_tokens"] = u.get("input_tokens", 0)
                            elif data.get("type") == "message_delta":
                                u = data.get("usage", {})
                                usage["completion_tokens"] = u.get("output_tokens", 0)
                        if data.get("type") == "content_block_delta" and data.get("delta", {}).get("type") == "text_delta":
                            yield data["delta"]["text"]
                    except json.JSONDecodeError:
                        continue
    
    def available(self) -> bool:
        return bool(self.api_key)


def create_llm_provider() -> LLMProvider:
    """Create LLM provider based on configuration."""
    from app.config import settings
    
    provider_name = settings.CAROLINA_LLM_PROVIDER
    api_key = settings.CAROLINA_LLM_API_KEY.get_secret_value()
    
    if provider_name == "openai":
        return OpenAIProvider(
            api_base=settings.CAROLINA_LLM_API_BASE,
            api_key=api_key,
            model=settings.CAROLINA_LLM_MODEL
        )
    elif provider_name == "anthropic":
        return AnthropicProvider(
            api_key=api_key,
            model=settings.CAROLINA_LLM_MODEL
        )
    elif provider_name == "gemini":
        # Gemini uses OpenAI-compatible endpoint
        return OpenAIProvider(
            api_base="https://generativelanguage.googleapis.com/v1beta/openai",
            api_key=api_key,
            model=settings.CAROLINA_LLM_MODEL
        )
    elif provider_name == "ollama":
        return OpenAIProvider(
            api_base=settings.CAROLINA_LLM_API_BASE or "http://localhost:11434/v1",
            api_key="not-needed",
            model=settings.CAROLINA_LLM_MODEL or "llama3.2"
        )
    else:
        raise ValueError(f"Unknown LLM provider: {provider_name}")
