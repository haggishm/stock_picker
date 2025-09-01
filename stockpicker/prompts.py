from __future__ import annotations

"""
LLM Prompt Builders
-------------------

Centralized helpers to construct clear, structured prompts for all LLM calls.

Each builder returns a ready-to-send user content string. Callers provide
domain inputs (strategy focus, search results, proposals) and optional
constraints (include/exclude sectors, exclude tickers) to guide outputs.

These helpers avoid duplication and keep prompt logic consistent across
agents and the manager.
"""

from typing import Iterable, Optional

from .search import WebResult


def _format_constraints(
    include_sectors: Optional[Iterable[str]] = None,
    exclude_sectors: Optional[Iterable[str]] = None,
    exclude_tickers: Optional[Iterable[str]] = None,
) -> str:
    """Render human-readable constraints text for prompts.

    - include_sectors: sectors to focus on (e.g., ["technology"]).
    - exclude_sectors: sectors to avoid (e.g., ["healthcare"]).
    - exclude_tickers: specific tickers to avoid (e.g., ["UNH"]).
    """
    parts: list[str] = []
    if include_sectors:
        parts.append("Only consider companies in these sectors: " + ", ".join(include_sectors))
    if exclude_sectors:
        parts.append("Exclude companies in these sectors: " + ", ".join(exclude_sectors))
    if exclude_tickers:
        parts.append("Do not propose these tickers: " + ", ".join(exclude_tickers))
    return ("\n" + "\n".join(parts)) if parts else ""


def build_queries_prompt(
    strategy_name: str,
    focus: str,
    *,
    include_sectors: Optional[Iterable[str]] = None,
    exclude_sectors: Optional[Iterable[str]] = None,
    exclude_tickers: Optional[Iterable[str]] = None,
) -> str:
    """Prompt for an agent to produce 3 diverse web search queries.

    Intent: Encourage breadth and relevance aligned to the agent's research
    focus; output must be a JSON object with a "queries" array.
    """
    return (
        "You are a stock research assistant. Generate 3 diverse web search queries "
        f"to discover promising US-listed stocks focusing on: {focus}. "
        "Prefer concrete catalysts or fundamentals. Output as a JSON object with a 'queries' array."
        + _format_constraints(include_sectors, exclude_sectors, exclude_tickers)
    )


def build_proposal_prompt(
    strategy_name: str,
    focus: str,
    results: list[WebResult],
    *,
    include_sectors: Optional[Iterable[str]] = None,
    exclude_sectors: Optional[Iterable[str]] = None,
    exclude_tickers: Optional[Iterable[str]] = None,
) -> str:
    """Prompt for an agent to propose a single stock from web results.

    Intent: Select one actionable idea aligned to the strategy focus, with a
    concise rationale, confidence score, and cited sources. The LLM must
    return JSON with keys: ticker, company, rationale, confidence (0-100),
    sources (array of URLs).
    """
    bullets = "\n".join([f"- {r.title} — {r.snippet[:160]} ({r.link})" for r in results])
    return (
        f"Given these web results, propose one best stock aligned with {focus}.\n"
        f"Results:\n{bullets}\n\n"
        "Return JSON with keys: ticker (uppercase), company, rationale (concise), confidence (0-100), sources (array of URLs)."
        + _format_constraints(include_sectors, exclude_sectors, exclude_tickers)
    )


def build_manager_prompt(
    proposals: list,  # expects objects with .agent_name, .ticker, .company, .confidence, .rationale
    *,
    include_sectors: Optional[Iterable[str]] = None,
    exclude_sectors: Optional[Iterable[str]] = None,
    exclude_tickers: Optional[Iterable[str]] = None,
) -> str:
    """Prompt for the portfolio manager to pick exactly one best stock.

    Intent: Weigh fundamentals, catalysts, and risk; be decisive. The LLM
    must return JSON with keys: ticker, company, rationale, confidence,
    sources (array).
    """
    bullets = "\n".join(
        [
            f"- {p.agent_name}: {p.ticker} — {p.company} (conf {p.confidence})\n  Reason: {p.rationale[:220]}"
            for p in proposals
        ]
    )
    extra = _format_constraints(include_sectors, exclude_sectors, exclude_tickers)
    return (
        "Given these agent proposals, choose exactly one stock. Be decisive and explain why it dominates now,"
        " balancing fundamentals, catalysts, and risk. Output JSON with keys: ticker, company, rationale,"
        " confidence (0-100), sources (array)."
        f"\n\nProposals:\n{bullets}{extra}"
    )

