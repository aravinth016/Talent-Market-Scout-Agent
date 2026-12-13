# Joveo Talent Market Scout Agent

A LangGraph-based agent that will research real job postings for a hiring request and produce an evidence-backed market brief.

## Current status

The prototype searches Adzuna, pauses for clarification and search-plan approval, and generates a market brief. It has a terminal interface and a small Streamlit UI. A local LangGraph Store remembers the preferred currency between runs.

The search node offers Adzuna as a LangChain `@tool` bound to the OpenRouter model. The model must call the tool, and the graph checks that the tool arguments still match the human-approved query and location before executing the search.

## Setup

Requires Python 3.10 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and add `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `OPENROUTER_API_KEY`. Do not commit `.env` or put real keys in `.env.example`.

## Run the web UI

After installing `requirements.txt` and adding the Adzuna and OpenRouter keys to `.env`, start the local app:

```bash
python -m streamlit run app.py
```

The page handles clarification and search-plan approval, then shows the market brief first. A button at the end opens a separate job-postings page with employer, location, posting date, source salary fields when available, expandable descriptions, and source links. Numbered controls at the bottom show 25 postings per page. Both pages have a New search button. The current UI is a single-user prototype; do not expose it publicly until user-specific preference storage and deployment secrets are configured.

Choose **Quick** to fetch up to 100 postings for a faster brief, or **Full** to fetch up to 250 and use the parallel batch-analysis path when the result set exceeds 200 postings.

The market brief converts annual salary amounts from the searched country's currency to your preferred currency when a reference rate is available. Because the basic Adzuna search response does not include a pay-period field, the annual period is treated as an explicit assumption; the brief states when salary data cannot be compared. Skill counts combine common spelling variants, including Postgres/PostgreSQL, and count each skill at most once per posting.

## Project layout

- `src/talent_market_scout/` — application code
- `samples/` — the two required sample runs
- `writeup/` — the one-page architecture and limitations write-up

The currency preference is stored in `data/preferences.sqlite` and ignored by Git. On later runs, press Enter to reuse the previous choice or enter a different three-letter code. This stores the preference for future display/normalization work; it does not convert salary values or change the current salary-comparability warning.


## LLM provider

Market analysis uses OpenRouter through the OpenAI-compatible LangChain client. Set OPENROUTER_API_KEY in your local .env file. OPENROUTER_MODEL defaults to google/gemma-4-26b-a4b-it:free and can be changed without editing code. Keep real API keys out of .env.example and Git.

## Sample runs for the assessment

The terminal saves each run under samples/clear_request/ or samples/ambiguous_request/, based on whether clarification was required. Each folder contains the brief in JSON and Markdown plus questions_and_answers.json. Run one specific, clear role/location and one vague request that triggers clarification to create both examples.
