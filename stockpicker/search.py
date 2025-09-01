from __future__ import annotations

"""
Serper (Google Search) integration for web research.

Exposes a single async function that returns normalized web results.
"""

from dataclasses import dataclass
from typing import List
import httpx


@dataclass
class WebResult:
    title: str
    link: str
    snippet: str
    source: str | None = None
    date: str | None = None


async def serper_search(query: str, num: int, api_key: str) -> List[WebResult]:
    """Run a Serper web search and return up to `num` results."""
    url = "https://google.serper.dev/search"
    headers = {
        "X-API-KEY": api_key,
        "Content-Type": "application/json",
    }
    payload = {"q": query, "num": max(1, min(num, 20))}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        results = []
        for item in data.get("organic", [])[:num]:
            results.append(
                WebResult(
                    title=item.get("title", ""),
                    link=item.get("link", ""),
                    snippet=item.get("snippet", ""),
                    source=item.get("source", None),
                    date=item.get("date", None),
                )
            )
        return results
    except Exception as e:
        # Surface a graceful failure path
        print(f"Serper error: {e}")
        return []
