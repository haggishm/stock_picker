from __future__ import annotations

"""
Portfolio manager that selects one best stock from agent proposals.

Uses the LLM to weigh tradeoffs and return a Decision with rationale.
"""

from dataclasses import dataclass
from typing import List

from .llm import AsyncLLM
from .config import Settings
from .agents import Proposal, Constraints
from .prompts import build_manager_prompt


@dataclass
class Decision:
    """Final selection details used for persistence and notification."""
    ticker: str
    company: str
    rationale: str
    chosen_from: list[str]
    confidence: int
    sources: list[str]
    price: float | None = None
    currency: str | None = None

    def as_markdown(self) -> str:
        price_part = ""
        if self.price is not None:
            if (self.currency or "").upper() in ("USD", "USDT", ""):
                price_part = f" ${self.price:,.2f}"
            else:
                price_part = f" {self.price:,.2f} {(self.currency or '').upper()}"
        lines = [
            f"# StockPicker Decision: {self.ticker}{price_part} — {self.company}",
            "",
            f"Confidence: {self.confidence}%",
            "",
            "## Rationale",
            self.rationale,
            "",
            "## Sources",
        ]
        lines += [f"- {s}" for s in self.sources]
        return "\n".join(lines)


async def select_best_pick(proposals: List[Proposal], settings: Settings, constraints: Constraints | None = None) -> Decision:
    llm = AsyncLLM(api_key=settings.openai_api_key or "", model=settings.openai_model)
    prompt = build_manager_prompt(
        proposals,
        include_sectors=(constraints.include_sectors if constraints else None),
        exclude_sectors=(constraints.exclude_sectors if constraints else None),
        exclude_tickers=(constraints.exclude_tickers if constraints else None),
    )
    j = await llm.complete_json(
        system="You are the portfolio manager making a single pick.",
        user=prompt,
        temperature=0.2,
        max_tokens=600,
    )
    chosen_from = [p.ticker for p in proposals]
    return Decision(
        ticker=j.get("ticker", "").upper(),
        company=j.get("company", ""),
        rationale=j.get("rationale", ""),
        chosen_from=chosen_from,
        confidence=int(j.get("confidence", 60)),
        sources=[s for s in j.get("sources", []) if isinstance(s, str)],
    )
