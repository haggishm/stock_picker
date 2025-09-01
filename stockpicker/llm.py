from __future__ import annotations

"""
Async wrapper over the OpenAI Chat Completions API.

Provides small helpers to request plain text or JSON-formatted responses.
"""

from typing import Iterable, Optional

from openai import AsyncOpenAI


class AsyncLLM:
    """Thin client around AsyncOpenAI with convenience methods."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini") -> None:
        self.client = AsyncOpenAI(api_key=api_key)
        self.model = model

    async def complete(
        self,
        system: Optional[str],
        user: str | Iterable[dict],
        temperature: float = 0.4,
        max_tokens: int = 800,
    ) -> str:
        """Return a plain text completion from system+user messages."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        if isinstance(user, str):
            messages.append({"role": "user", "content": user})
        else:
            messages.extend(user)
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content or ""

    async def complete_json(
        self,
        system: Optional[str],
        user: str | Iterable[dict],
        temperature: float = 0.2,
        max_tokens: int = 1000,
    ) -> dict:
        """Return a JSON-decoded object using response_format=json_object."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        if isinstance(user, str):
            messages.append({"role": "user", "content": user})
        else:
            messages.extend(user)
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
        )
        content = resp.choices[0].message.content or "{}"
        import json

        return json.loads(content)
