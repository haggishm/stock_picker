from __future__ import annotations

"""
Async research agents that propose stocks based on web results.

Each strategy generates search queries via LLM, performs Serper searches,
deduplicates results, and asks LLM to produce a single Proposal.
"""

from dataclasses import dataclass
from typing import List, Optional
import asyncio

from .config import Settings
from .llm import AsyncLLM
from .search import serper_search, WebResult
from .prompts import build_queries_prompt, build_proposal_prompt


@dataclass
class ResearchStrategy:
    """Lightweight descriptor of an agent's research focus."""
    name: str
    focus: str


@dataclass
class Proposal:
    """A single agent's stock idea proposal."""
    agent_name: str
    ticker: str
    company: str
    rationale: str
    confidence: int
    sources: list[str]


@dataclass
class Constraints:
    """Optional constraints to steer agent selection and reduce repeats."""
    include_sectors: Optional[List[str]] = None
    exclude_sectors: Optional[List[str]] = None
    exclude_tickers: Optional[List[str]] = None


def _include(constraints: Optional[Constraints]):
    return (constraints.include_sectors if constraints else None)


def _exclude(constraints: Optional[Constraints]):
    return (
        (constraints.exclude_sectors if constraints else None),
        (constraints.exclude_tickers if constraints else None),
    )


async def run_one_agent(
    strategy: ResearchStrategy, settings: Settings, max_results: int, constraints: Optional[Constraints]
) -> Optional[Proposal]:
    llm = AsyncLLM(api_key=settings.openai_api_key or "", model=settings.openai_model)

    inc = _include(constraints)
    exc_sec, exc_tix = _exclude(constraints)

    q_json = await llm.complete_json(
        system=f"You are {strategy.name}.",
        user=build_queries_prompt(
            strategy_name=strategy.name,
            focus=strategy.focus,
            include_sectors=inc,
            exclude_sectors=exc_sec,
            exclude_tickers=exc_tix,
        ),
        temperature=0.5,
        max_tokens=300,
    )
    queries = q_json.get("queries", [])
    all_results: list[WebResult] = []
    # Run Serper queries concurrently for this agent
    tasks = [serper_search(q, num=max_results, api_key=settings.serper_api_key or "") for q in queries]
    results_lists = await asyncio.gather(*tasks, return_exceptions=True)
    for rl in results_lists:
        if isinstance(rl, Exception):
            continue
        all_results.extend(rl)
    # Deduplicate by link to reduce repetition across queries
    seen = set()
    deduped: list[WebResult] = []
    for r in all_results:
        if r.link and r.link not in seen:
            seen.add(r.link)
            deduped.append(r)
    deduped = deduped[: max_results * 2]  # cap

    if not deduped:
        return None

    p_json = await llm.complete_json(
        system=f"You are {strategy.name} producing a single actionable pick.",
        user=build_proposal_prompt(
            strategy_name=strategy.name,
            focus=strategy.focus,
            results=deduped,
            include_sectors=inc,
            exclude_sectors=exc_sec,
            exclude_tickers=exc_tix,
        ),
        temperature=0.2,
        max_tokens=500,
    )
    try:
        return Proposal(
            agent_name=strategy.name,
            ticker=p_json.get("ticker", "").upper(),
            company=p_json.get("company", ""),
            rationale=p_json.get("rationale", ""),
            confidence=int(p_json.get("confidence", 50)),
            sources=[s for s in p_json.get("sources", []) if isinstance(s, str)],
        )
    except Exception:
        return None


async def run_research_agents(
    strategies: List[ResearchStrategy],
    max_results: int,
    settings: Settings,
    concurrent: bool = True,
    constraints: Optional[Constraints] = None,
) -> List[Proposal]:
    proposals: list[Proposal] = []
    if concurrent:
        tasks = [run_one_agent(s, settings, max_results, constraints) for s in strategies]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for p in results:
            if isinstance(p, Exception):
                continue
            if p and p.ticker:
                proposals.append(p)
    else:
        for s in strategies:
            p = await run_one_agent(s, settings, max_results, constraints)
            if p and p.ticker:
                proposals.append(p)
    return proposals
