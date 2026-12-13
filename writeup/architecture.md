# Talent Market Scout Agent: Architecture and Limitations

## Architecture

The agent is an explicit LangGraph workflow with a typed `ScoutState`. The state carries the role, location, country, preferred currency, clarification history, planned query, search history, postings, errors, and final brief. Separate nodes save preferences, assess the request, clarify missing details, plan and approve a search, fetch and deduplicate results, broaden a low-volume search, and generate the brief. The model receives an Adzuna search function as a LangChain `@tool`; its tool call is checked against the user-approved query and location before execution. Pydantic validates normalized postings and the model's narrative output. OpenRouter is accessed through LangChain's OpenAI-compatible client.

Long-term preference memory uses LangGraph's SQLite-backed `SqliteStore`, compiled into the graph and accessed from a graph node. The local CLI uses one local-user namespace; the database lives at `data/preferences.sqlite` and is excluded from Git. The currency is reused as a preference, but does not currently convert salary values or make salary postings comparable.

For up to 200 unique postings, the agent computes summary metrics and asks the model for a structured narrative. Above 200, it uses LangGraph `Send` to analyze groups of 50 in parallel, then merges their findings into one brief. The JSON and Markdown brief are saved with run notes.

## Human in the loop

A vague request pauses at `clarify_request`. The graph uses a checkpointer and thread ID to retain state; the CLI collects the user's answer and resumes the same run. After planning, `approve_search_plan` pauses again so the user can accept or edit the query before any API request is made.

## Failure modes and limitations

The request-clarity check is currently rule-based and only catches a small set of vague titles and broad locations. Adzuna may return service errors or too few postings; the API client retries transient errors, and the graph broadens a low-volume query up to twice. If it remains small, the brief flags the limitation. OpenRouter free models can be rate-limited or return malformed JSON; Pydantic validates output and a single alternate free-model attempt is used for malformed responses.

Salary values are treated as annual and local to the searched country, then converted to the user's preferred currency using the latest available Frankfurter reference rate. This period interpretation is an explicit assumption because Adzuna's basic search result does not include a per-posting pay-period field. If a currency conversion is unavailable, those values are excluded from comparable salary metrics. Skill counts use canonical names and spelling variants (for example, Postgres and PostgreSQL count as one skill); keyword matching remains approximate. Adzuna results are a sample from one aggregator, not a complete labor-market census. The source board behind a redirect link and a job's application deadline may not be available in the API result. A minimal Streamlit UI handles both pauses and separates the brief from paginated listings. The app is not deployed, and its preference namespace is still a single local-user profile.

## What I would build next

Next, publish a clean public repository, record the 2–3 minute walkthrough, and deploy the Streamlit app with secrets configured outside the repository and user-specific preference storage.
