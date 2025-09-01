from __future__ import annotations

"""
Market data price fetchers (async) with a provider cascade.

Providers (in order):
- Financial Modeling Prep (if FMP_API_KEY set)
- Yahoo Finance (public endpoint)
- Stooq (CSV daily close)
- Serper-based heuristic scrape (last resort)
"""

from dataclasses import dataclass
from typing import Optional, List
import os
import re
import httpx


@dataclass
class PriceQuote:
    """Normalized price quote with optional currency."""
    ticker: str
    price: float
    currency: str | None = None

    def pretty(self) -> str:
        cur = (self.currency or "").upper()
        if cur in ("USD", "USDT"):
            return f"${self.price:,.2f}"
        if cur:
            return f"{self.price:,.2f} {cur}"
        return f"{self.price:,.2f}"


async def _get_yahoo_price(ticker: str, timeout: int = 8) -> Optional[PriceQuote]:
    try:
        url = "https://query1.finance.yahoo.com/v7/finance/quote"
        params = {"symbols": ticker}
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(url, params=params)
            r.raise_for_status()
            data = r.json()
        results = data.get("quoteResponse", {}).get("result", [])
        if not results:
            return None
        q = results[0]
        price = q.get("regularMarketPrice")
        currency = q.get("currency")
        if price is None:
            return None
        return PriceQuote(ticker=ticker.upper(), price=float(price), currency=currency)
    except Exception:
        return None


async def _get_stooq_price(ticker: str, timeout: int = 8) -> Optional[PriceQuote]:
    """Fetch from Stooq CSV endpoint for US stocks.
    Uses the .us suffix; returns USD.
    """
    try:
        t = ticker.lower()
        url = f"https://stooq.com/q/l/?s={t}.us&i=d"
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(url)
            r.raise_for_status()
            # Expected CSV header: Symbol,Date,Time,Open,High,Low,Close,Volume
            lines: List[str] = r.text.strip().splitlines()
        if len(lines) < 2:
            return None
        header = lines[0].split(",")
        vals = lines[1].split(",")
        if len(vals) < 8:
            return None
        close_idx = header.index("Close") if "Close" in header else 6
        price = float(vals[close_idx])
        return PriceQuote(ticker=ticker.upper(), price=price, currency="USD")
    except Exception:
        return None


async def _get_fmp_price(ticker: str, timeout: int = 8) -> Optional[PriceQuote]:
    """Fetch from Financial Modeling Prep (requires FMP_API_KEY)."""
    api_key = os.getenv("FMP_API_KEY")
    if not api_key:
        return None
    try:
        url = f"https://financialmodelingprep.com/api/v3/quote-short/{ticker.upper()}"
        params = {"apikey": api_key}
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(url, params=params)
            r.raise_for_status()
            data = r.json()
        if not isinstance(data, list) or not data:
            return None
        price = data[0].get("price")
        if price is None:
            return None
        return PriceQuote(ticker=ticker.upper(), price=float(price), currency="USD")
    except Exception:
        return None


async def _get_serper_scrape_price(ticker: str, timeout: int = 8) -> Optional[PriceQuote]:
    """Fallback: use Serper search to parse a price from snippets.
    Requires SERPER_API_KEY and relies on heuristic parsing; last resort.
    """
    api_key = os.getenv("SERPER_API_KEY")
    if not api_key:
        return None
    try:
        # Late import to avoid cycles
        from .search import serper_search  # type: ignore

        results = await serper_search(f"{ticker} stock price", num=5, api_key=api_key)
        rx = re.compile(r"\$?([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{1,2})|[0-9]+(?:\.[0-9]{1,2}))")
        for r in results:
            for m in rx.finditer(r.snippet or ""):
                # naive filter; treat first match as price
                try:
                    val = float(m.group(1).replace(",", ""))
                    if val > 0:
                        return PriceQuote(ticker=ticker.upper(), price=val, currency="USD")
                except Exception:
                    continue
        return None
    except Exception:
        return None


async def get_current_price(ticker: str, timeout: int = 8) -> Optional[PriceQuote]:
    """Fetch current price using a provider cascade: FMP → Yahoo → Stooq → Serper scrape.

    Returns None on failure.
    """
    for provider in (_get_fmp_price, _get_yahoo_price, _get_stooq_price, _get_serper_scrape_price):
        q = await provider(ticker, timeout=timeout)  # type: ignore[arg-type]
        if q:
            return q
    return None
