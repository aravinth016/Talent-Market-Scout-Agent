from typing import Any
from .models import JobPosting

COUNTRY_CURRENCY = {
    "au": "AUD", "at": "EUR", "be": "EUR", "br": "BRL", "ca": "CAD",
    "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP",
    "in": "INR", "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD",
    "pl": "PLN", "sg": "SGD", "us": "USD", "za": "ZAR",
}

def _number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None

def normalize_and_deduplicate(rows: list[dict[str, Any]], country: str = "in") -> tuple[list[JobPosting], int]:
    jobs = []
    seen = set()
    for row in rows:
        company = row.get("company") or {}
        location = row.get("location") or {}
        title = str(row.get("title") or "Untitled").strip()
        employer = company.get("display_name") if isinstance(company, dict) else None
        place = location.get("display_name") if isinstance(location, dict) else None
        url = row.get("redirect_url")
        identity = str(row.get("id") or url or f"{title}|{employer}|{place}|{row.get('created')}")
        if identity in seen:
            continue
        seen.add(identity)
        low, high = _number(row.get("salary_min")), _number(row.get("salary_max"))
        estimated = bool(row.get("salary_is_predicted", False))
        salary_currency = COUNTRY_CURRENCY.get(country.lower())
        jobs.append(JobPosting(posting_id=identity, title=title, employer=employer, location=place, posted_at=row.get("created"), salary_min=low, salary_max=high, salary_currency=salary_currency if low is not None or high is not None else None, salary_period="year" if low is not None or high is not None else None, salary_is_estimated=estimated, salary_disclosed=(low is not None or high is not None) and not estimated, description=row.get("description"), url=url))
    return jobs, len(rows) - len(jobs)
