OpenAI Agentic Stock Picker
===========================

An agentic Python CLI that:

- Spins up multiple research agents to search the web (Serper API).
- Uses an LLM manager to select the best single stock pick and explain why.
- Persists picks and proposals in a local SQLite DB with a simple watchlist.
- Sends an email notification of the final decision via SendGrid.

Setup
-----

- Python 3.12+
- Install dependencies: `pip install .` (uses `pyproject.toml`).
- Create a `.env` file by copying `.env.example` and filling in values.
- Environment variables (loaded from `.env` automatically):
  - `OPENAI_API_KEY`: Required for LLM.
  - `OPENAI_MODEL`: Optional, defaults to `gpt-4o-mini`.
  - `SERPER_API_KEY`: Required for web search.
  - `SENDGRID_API_KEY`: Optional for email.
  - `SENDGRID_FROM`: Optional sender email (required if emailing).
  - `SENDGRID_TO`: Optional default recipient email.

Usage
-----

- Run agents and select a pick:
  `python main.py run --add-to-watchlist --email-to you@example.com`
  - To point at a custom `.env` file or directory: add `--env C:\\path\\to\\.env` or `--env C:\\path\\to\\folder`.

- Manage watchlist:
  - Add: `python main.py watchlist add AAPL --notes "long-term moat"`
  - Remove: `python main.py watchlist remove AAPL`
  - List: `python main.py watchlist list`
  - Check headlines: `python main.py watchlist check`

- Show history:
  `python main.py history --limit 10`

Notes
-----

- This project uses Serper for search snippets only; for richer analysis, extend agents to fetch and summarize page content.
- The DB file defaults to `stockpicker.db` at the project root.
- Email send is best-effort and logs errors if SendGrid config is missing.
- Live price source defaults to Yahoo Finance; if unavailable, the app falls back to FMP (if `FMP_API_KEY` is set), then Stooq, then a Serper-based heuristic scrape.
