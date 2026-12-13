import time
import requests
from langchain_core.tools import tool

from .config import APP_ID, APP_KEY

class AdzunaError(RuntimeError):
    pass

class AdzunaClient:
    def __init__(self, app_id, app_key, timeout=20, max_attempts=3):
        if not app_id or not app_key:
            raise AdzunaError("Add ADZUNA_APP_ID and ADZUNA_APP_KEY to .env")
        self.app_id, self.app_key = app_id, app_key
        self.timeout, self.max_attempts = timeout, max_attempts

    def search(self, role, location, country="in", per_page=20, page=1):
        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
        params = {"app_id": self.app_id, "app_key": self.app_key, "what": role, "where": location, "results_per_page": per_page, "content-type": "application/json"}
        for attempt in range(self.max_attempts):
            try:
                response = requests.get(url, params=params, timeout=self.timeout)
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt + 1 < self.max_attempts:
                        wait = response.headers.get("Retry-After")
                        try:
                            delay = min(float(wait), 10) if wait else 2 ** attempt
                        except ValueError:
                            delay = 2 ** attempt
                        time.sleep(delay)
                        continue
                    raise AdzunaError(f"Adzuna is temporarily unavailable (HTTP {response.status_code}). Try again later.")
                if response.status_code in (401, 403):
                    raise AdzunaError("Adzuna rejected the credentials. Check ADZUNA_APP_ID and ADZUNA_APP_KEY in .env.")
                response.raise_for_status()
                payload = response.json()
            except requests.Timeout as exc:
                if attempt + 1 < self.max_attempts:
                    time.sleep(2 ** attempt)
                    continue
                raise AdzunaError("Adzuna timed out after several attempts. Try again later.") from exc
            except AdzunaError:
                raise
            except requests.RequestException as exc:
                raise AdzunaError("Could not connect to Adzuna. Check your connection and try again.") from exc
            except ValueError as exc:
                raise AdzunaError("Adzuna returned invalid JSON.") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("results", []), list):
                raise AdzunaError("Adzuna response did not contain a results list.")
            return payload
        raise AdzunaError("Adzuna request failed after retries.")


@tool
def search_adzuna_postings(
    query: str,
    location: str,
    country: str = "in",
    page_limit: int = 2,
) -> dict:
    """Search Adzuna for real job postings matching a role and location.

    Use the approved query and location exactly as supplied. The page limit is
    capped at five pages of 50 postings each.
    """
    page_limit = max(1, min(int(page_limit), 5))
    client = AdzunaClient(APP_ID, APP_KEY)
    rows = []
    total = 0
    pages_fetched = 0
    for page in range(1, page_limit + 1):
        data = client.search(query, location, country, per_page=50, page=page)
        page_rows = data.get("results", [])
        total = int(data.get("count", total) or total)
        pages_fetched += 1
        rows.extend(page_rows)
        if len(page_rows) < 50 or len(rows) >= min(total, page_limit * 50):
            break
    return {"results": rows, "count": total, "pages_fetched": pages_fetched}
