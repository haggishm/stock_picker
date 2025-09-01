"""
CLI entrypoint for the Agentic Stock Picker.

- Loads configuration (with optional .env)
- Runs async agents to gather proposals via Serper + LLM
- Uses a manager (LLM) to select one pick
- Persists runs, proposals, and picks in SQLite
- Sends an optional email notification via SendGrid
"""

import argparse
import asyncio
from datetime import datetime, timezone
from typing import List

from stockpicker.config import ensure_env_vars, Settings, load_env_file, LOADED_ENV_PATH
from stockpicker.memory import Memory
from stockpicker.notify import send_email_via_sendgrid


def cmd_run(args: argparse.Namespace) -> None:
    """Run agents → pick → persist → optional email."""
    if args.env:
        load_env_file(args.env, override=True)
    settings = Settings.from_env()
    ensure_env_vars(settings)

    # Resolve DB path
    db_path = args.db or settings.default_db_path or "stockpicker.db"
    memory = Memory(db_path=db_path)
    memory.init()

    # Import here to keep CLI import cost small
    from stockpicker.agents import ResearchStrategy, run_research_agents, Constraints
    from stockpicker.manager import select_best_pick

    # Preset research strategies (agents)
    strategies: List[ResearchStrategy] = [
        ResearchStrategy(name="Growth Hunter", focus="high-revenue growth and TAM"),
        ResearchStrategy(name="Value Sleuth", focus="undervalued vs. cash flows and peers"),
        ResearchStrategy(name="Momentum Tracker", focus="positive price momentum and catalysts"),
        ResearchStrategy(name="News Scanner", focus="fresh news and analyst upgrades"),
    ]

    # Merge CLI args with config defaults
    include_sectors_cli = [s.strip() for s in (args.include_sectors or "").split(",") if s.strip()]
    exclude_sectors_cli = [s.strip() for s in (args.exclude_sectors or "").split(",") if s.strip()]
    include_sectors = include_sectors_cli or settings.default_include_sectors
    exclude_sectors = exclude_sectors_cli or settings.default_exclude_sectors
    avoid_last = args.avoid_last if args.avoid_last is not None else (settings.default_avoid_last or 0)
    max_results = args.max_results if args.max_results is not None else (settings.default_max_results or 5)
    sequential = args.sequential or settings.default_sequential
    add_to_watchlist = args.add_to_watchlist or settings.default_add_to_watchlist
    email_to = args.email_to or settings.default_email_to or settings.sendgrid_to

    constraints = Constraints(
        include_sectors=include_sectors,
        exclude_sectors=exclude_sectors,
        exclude_tickers=None,
    )
    if avoid_last and avoid_last > 0:
        recent = memory.list_picks(limit=avoid_last)
        tickers = [r["ticker"] for r in recent]
        constraints.exclude_tickers = list({t for t in tickers}) or None

    async def _run_all():
        # Agents fan-out
        proposals_local = await run_research_agents(
            strategies=strategies,
            max_results=max_results,
            settings=settings,
            concurrent=not sequential,
            constraints=constraints,
        )
        if not proposals_local:
            return None, None, ""
        # Manager selection
        decision_local = await select_best_pick(proposals_local, settings=settings, constraints=constraints)
        # Price (best-effort)
        price_part_local = ""
        try:
            from stockpicker.market import get_current_price
            quote = await get_current_price(decision_local.ticker)
            if quote:
                decision_local.price = quote.price
                decision_local.currency = quote.currency
                price_part_local = f" {quote.pretty()}"
        except Exception:
            pass
        # Email (optional)
        if email_to:
            await send_email_via_sendgrid(
                api_key=settings.sendgrid_api_key,
                from_email=settings.sendgrid_from,
                to_email=email_to,
                subject=f"StockPicker Decision: {decision_local.ticker}{price_part_local}",
                content=decision_local.as_markdown(),
            )
        return proposals_local, decision_local, price_part_local

    proposals, decision, price_part = asyncio.run(_run_all())
    if not proposals or not decision:
        print("No proposals generated. Check API keys and connectivity.")
        return

    # Persist artifacts
    run_id = memory.record_run(started_at=datetime.now(timezone.utc), decision=decision)
    for p in proposals:
        memory.record_proposal(run_id=run_id, proposal=p)
    pick_id = memory.record_pick(decision)

    # Watchlist (optional)
    if add_to_watchlist:
        memory.add_to_watchlist(decision.ticker, notes="auto-added from decision")

    # Console summary
    print(f"Selected: {decision.ticker}{price_part} — {decision.company}")
    print(f"Reason: {decision.rationale[:180]}...")
    print(f"Saved run {run_id} and pick {pick_id} to DB {memory.db_path}")


def cmd_watchlist(args: argparse.Namespace) -> None:
    """Watchlist management (add/remove/list) and headline check."""
    if args.env:
        load_env_file(args.env, override=True)
    settings = Settings.from_env()
    ensure_env_vars(settings, allow_missing_openai=True)
    db_path = args.db or settings.default_db_path or "stockpicker.db"
    memory = Memory(db_path=db_path)
    memory.init()

    if args.action == "add":
        memory.add_to_watchlist(args.ticker.upper(), notes=args.notes or "")
        print(f"Added {args.ticker.upper()} to watchlist.")
        return
    if args.action == "remove":
        memory.remove_from_watchlist(args.ticker.upper())
        print(f"Removed {args.ticker.upper()} from watchlist.")
        return
    if args.action == "list":
        items = memory.list_watchlist()
        if not items:
            print("Watchlist empty.")
            return
        for w in items:
            print(f"- {w['ticker']} (added {w['added_at']}) — {w['notes']}")
        return
    if args.action == "check":
        # Fetch a quick headline for each ticker
        from stockpicker.search import serper_search
        items = memory.list_watchlist()
        if not items:
            print("Watchlist empty.")
            return
        async def _check_all():
            import asyncio as _aio
            async def _check_one(ticker: str):
                q = f"{ticker} stock price news today"
                return await serper_search(q, num=5, api_key=settings.serper_api_key or "")
            tasks = [_check_one(w['ticker']) for w in items]
            return await _aio.gather(*tasks, return_exceptions=True)
        results_list = asyncio.run(_check_all())
        for w, res in zip(items, results_list):
            results = [] if isinstance(res, Exception) else res
            headline = results[0].title if results else "No results"
            memory.update_watchlist_status(w['ticker'], status=headline)
            print(f"{w['ticker']}: {headline}")


def cmd_history(args: argparse.Namespace) -> None:
    """Show past picks with stored price if available."""
    if args.env:
        load_env_file(args.env, override=True)
    settings = Settings.from_env()
    db_path = args.db or settings.default_db_path or "stockpicker.db"
    memory = Memory(db_path=db_path)
    memory.init()
    rows = memory.list_picks(limit=args.limit)
    for r in rows:
        price = r.get("price")
        currency = (r.get("currency") or "").upper()
        if price is not None:
            price_str = f" ${price:,.2f}" if currency in ("", "USD", "USDT") else f" {price:,.2f} {currency}"
        else:
            price_str = ""
        print(f"{r['picked_at']} — {r['ticker']}{price_str}: {r['company']} ({r['confidence']}%)")


def cmd_config_test(args: argparse.Namespace) -> None:
    """Print config and which .env (if any) was loaded."""
    if args.env:
        load_env_file(args.env, override=True)
    settings = Settings.from_env()
    print("Config snapshot:")
    print(f"OPENAI_API_KEY: {'set' if settings.openai_api_key else 'missing'}")
    print(f"OPENAI_MODEL: {settings.openai_model}")
    print(f"SERPER_API_KEY: {'set' if settings.serper_api_key else 'missing'}")
    print(f"SENDGRID_API_KEY: {'set' if settings.sendgrid_api_key else 'missing'}")
    print(f"SENDGRID_FROM: {settings.sendgrid_from or 'missing'}")
    print(f"SENDGRID_TO: {settings.sendgrid_to or 'missing'}")
    print(f"DOTENV_PATH: {LOADED_ENV_PATH or 'auto/none'}")


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser and subcommands."""
    p = argparse.ArgumentParser(description="Agentic AI Stock Picker")
    p.add_argument("--db", default=None, help="Path to SQLite DB file (overrides config)")
    p.add_argument("--env", default=None, help="Path to .env file or directory containing it")

    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("run", help="Run research agents and select a pick")
    pr.add_argument("--max-results", type=int, default=None, help="Serper results per agent (overrides config)")
    pr.add_argument("--sequential", action="store_true", help="Run agents sequentially")
    pr.add_argument("--add-to-watchlist", action="store_true", help="Add final pick to watchlist")
    pr.add_argument("--email-to", default=None, help="Override recipient email (overrides config)")
    pr.add_argument("--include-sectors", default=None, help="Comma-separated sectors to include (overrides config)")
    pr.add_argument("--exclude-sectors", default=None, help="Comma-separated sectors to exclude (overrides config)")
    pr.add_argument("--avoid-last", type=int, default=None, help="Avoid tickers picked in the last N decisions (overrides config)")
    pr.set_defaults(func=cmd_run)

    pw = sub.add_parser("watchlist", help="Manage and check watchlist")
    pw_sub = pw.add_subparsers(dest="action", required=True)
    pwa = pw_sub.add_parser("add")
    pwa.add_argument("ticker")
    pwa.add_argument("--notes", default=None)
    pwa.set_defaults(func=cmd_watchlist)
    pwr = pw_sub.add_parser("remove")
    pwr.add_argument("ticker")
    pwr.set_defaults(func=cmd_watchlist)
    pwl = pw_sub.add_parser("list")
    pwl.set_defaults(func=cmd_watchlist)
    pwc = pw_sub.add_parser("check")
    pwc.set_defaults(func=cmd_watchlist)

    ph = sub.add_parser("history", help="Show past picks")
    ph.add_argument("--limit", type=int, default=20)
    ph.set_defaults(func=cmd_history)

    pc = sub.add_parser("config-test", help="Print config and key status")
    pc.set_defaults(func=cmd_config_test)

    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

