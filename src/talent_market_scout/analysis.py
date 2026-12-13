from collections import Counter
from datetime import datetime, timedelta, timezone
import re
from statistics import median, quantiles
from typing import Literal
from functools import lru_cache
from pydantic import BaseModel, Field
import requests
from .llm import get_structured_model

SKILL_VARIANTS = {
    "Python": ("python",),
    "SQL": ("sql",),
    "PostgreSQL": ("postgresql", "postgres", "postgre sql"),
    "JavaScript": ("javascript", "java script", "js"),
    "TypeScript": ("typescript", "type script", "ts"),
    "Machine Learning": ("machine learning", "ml"),
    "Deep Learning": ("deep learning",),
    "PyTorch": ("pytorch", "py torch"),
    "TensorFlow": ("tensorflow", "tensor flow"),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure", "microsoft azure"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s", "kube"),
    "LLMs": ("llm", "llms", "large language model", "large language models"),
    "Generative AI": ("generative ai", "genai", "gen ai"),
    "NLP": ("nlp", "natural language processing"),
    "Pandas": ("pandas",),
    "Apache Spark": ("apache spark", "pyspark", "spark"),
}


def _mentions_variant(text: str, variant: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(variant) + r"(?![a-z0-9])", text) is not None


@lru_cache(maxsize=64)
def _fx_rate(source: str, target: str) -> tuple[float | None, str | None]:
    if source == target:
        return 1.0, None
    try:
        response = requests.get(
            f"https://api.frankfurter.dev/v2/rate/{source}/{target}", timeout=5
        )
        response.raise_for_status()
        payload = response.json()
        return float(payload["rate"]), str(payload.get("date") or "") or None
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return None, None

class Insight(BaseModel):
    finding: str
    confidence: Literal["high", "medium", "low"]
    postings_behind: int = Field(ge=0)


class BatchAnalysis(BaseModel):
    batch_index: int
    concise_findings: list[str]
    skills_observed: list[str]
    caveats: list[str]

def analyze_posting_batch(role: str, location: str, postings: list[dict], batch_index: int) -> dict:
    # Keep batch evidence compact: long descriptions can crowd out the required
    # response fields, especially on smaller free models.
    evidence = [
        {
            "title": posting.get("title"),
            "employer": posting.get("employer"),
            "location": posting.get("location"),
            "description": (posting.get("description") or "")[:700],
            "salary_min": posting.get("salary_min"),
            "salary_max": posting.get("salary_max"),
            "salary_is_estimated": posting.get("salary_is_estimated"),
        }
        for posting in postings
    ]
    prompt = (
        "Analyze this batch for a talent-market brief. Return exactly one JSON object matching this schema; "
        "do not return a report, title, or alternate field names. Required keys are batch_index (integer), "
        "concise_findings (array of strings), skills_observed (array of strings), and caveats (array of strings). "
        "Do not infer salary statistics or combine counts across batches. Only report patterns visible in this batch.\n"
        f"Schema: {BatchAnalysis.model_json_schema()}\n"
        f"Batch index: {batch_index}; role: {role}; location: {location}; postings in batch: {len(postings)}\n"
        f"Evidence: {evidence}"
    )
    try:
        result = get_structured_model(BatchAnalysis).invoke(prompt)
    except Exception:
        try:
            # Some free model routes ignore the requested JSON shape. Give one
            # alternate route a chance, then fall back to local evidence only.
            retry_prompt = prompt + "\nOutput only the four required keys, with no extra keys or prose."
            result = get_structured_model(BatchAnalysis, model="openrouter/free").invoke(retry_prompt)
        except Exception:
            result = None

    if result is None:
        skill_terms = (
            "Python", "SQL", "Machine Learning", "Deep Learning", "PyTorch",
            "TensorFlow", "AWS", "Azure", "Docker", "Kubernetes", "LLM",
            "Generative AI", "NLP", "Spark", "Databricks",
        )
        joined_text = " ".join(
            f"{posting.get('title') or ''} {posting.get('description') or ''}"
            for posting in postings
        ).lower()
        observed = [term for term in skill_terms if term.lower() in joined_text]
        data = {
            "batch_index": batch_index,
            "concise_findings": [
                f"Analyzed {len(postings)} postings in this batch; the model response could not be validated, so no generated market patterns are included."
            ],
            "skills_observed": observed,
            "caveats": [
                "The model returned an incompatible JSON shape twice; listed skills are simple keyword matches and may be approximate."
            ],
        }
    else:
        data = result.model_dump()
    data["postings_in_batch"] = len(postings)
    return data

class Narrative(BaseModel):
    summary: str
    insights: list[Insight]
    recommended_title: str
    salary_recommendation: str
    skills_to_highlight: list[str]
    hiring_outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    outlook_reason: str

def compute_metrics(postings: list[dict], target_currency: str = "INR") -> dict:
    now = datetime.now(timezone.utc)
    recent = 0
    employers = Counter()
    disclosed = []
    comparable_midpoints = []
    fx_dates = set()
    incomparable_reasons = set()
    skill_counts = Counter()
    for job in postings:
        if job.get("employer"):
            employers[job["employer"]] += 1
        try:
            posted = datetime.fromisoformat((job.get("posted_at") or "").replace("Z", "+00:00"))
            recent += posted >= now - timedelta(days=30)
        except (ValueError, TypeError):
            pass
        if job.get("salary_disclosed") and not job.get("salary_is_estimated"):
            low, high = job.get("salary_min"), job.get("salary_max")
            value = [x for x in (low, high) if isinstance(x, (int, float))]
            if value:
                disclosed.append(job)
                source_currency = job.get("salary_currency")
                source_period = job.get("salary_period")
                if not source_currency or source_period != "year":
                    incomparable_reasons.add("currency or annual pay period is unknown")
                    continue
                rate, rate_date = _fx_rate(source_currency, target_currency)
                if rate is None:
                    incomparable_reasons.add(f"no exchange rate available for {source_currency} to {target_currency}")
                    continue
                if rate_date:
                    fx_dates.add(rate_date)
                annual_low = (low if low is not None else high) * rate
                annual_high = (high if high is not None else low) * rate
                comparable_midpoints.append((annual_low + annual_high) / 2)
        text = ((job.get("title") or "") + " " + (job.get("description") or "")).lower()
        for skill, variants in SKILL_VARIANTS.items():
            if any(_mentions_variant(text, term) for term in variants):
                skill_counts[skill] += 1
    quartiles = None
    if len(comparable_midpoints) >= 2:
        quartiles = quantiles(comparable_midpoints, n=4, method="inclusive")
    salary = {
        "disclosed_postings": len(disclosed),
        "comparable_postings": len(comparable_midpoints),
        "disclosure_share": round(len(disclosed) / len(postings), 3) if postings else 0,
        "median": median(comparable_midpoints) if comparable_midpoints else None,
        "middle_50_min": quartiles[0] if quartiles else None,
        "middle_50_max": quartiles[2] if quartiles else None,
        "currency": target_currency if comparable_midpoints else None,
        "period": "year" if comparable_midpoints else None,
        "exchange_rate_dates": sorted(fx_dates),
    }
    period_note = "Adzuna search salary values are treated as annual amounts in the selected country's local currency."
    if incomparable_reasons:
        period_note += " Some disclosed salaries were excluded: " + "; ".join(sorted(incomparable_reasons)) + "."
    if not comparable_midpoints:
        period_note += " No comparable salary band could be calculated from this result set."
    return {"posting_count": len(postings), "postings_last_30_days": recent, "top_employers": employers.most_common(5), "compensation": salary, "top_skills": skill_counts.most_common(10), "data_note": period_note}

def create_market_brief(role: str, location: str, postings: list[dict], insufficient: bool, batch_analyses: list[dict] | None = None, target_currency: str = "INR") -> dict:
    metrics = compute_metrics(postings, target_currency)
    if not postings:
        return {
            "role": role,
            "location": location,
            "summary": f"No job postings were found for {role} in {location} after the available search attempts. There is not enough evidence to estimate demand, compensation, required skills, or hiring difficulty.",
            "insights": [],
            "recommendations": {
                "title": role,
                "salary_band": "No comparable salary data is available.",
                "skills": [],
            },
            "hiring_outlook": {
                "label": "Competitive",
                "reason": "No postings were found, so the market cannot be classified; this label is an unassessed placeholder.",
            },
            "metrics": metrics,
            "run_notes": {
                "postings_analyzed": 0,
                "insufficient_postings_after_two_broadenings": True,
                "salary_comparability_note": metrics["data_note"],
                "confidence_rubric": {
                    "high": "direct computed facts or patterns supported by at least 20% of postings",
                    "medium": "pattern supported by at least 10% or consistent across multiple independent postings",
                    "low": "thin evidence, keyword-derived findings, or findings affected by missing or inconsistent fields",
                },
            },
        }
    evidence = [{"title": p.get("title"), "employer": p.get("employer"), "location": p.get("location"), "salary_min": p.get("salary_min"), "salary_max": p.get("salary_max"), "salary_is_estimated": p.get("salary_is_estimated"), "description_excerpt": (p.get("description") or "")[:500]} for p in postings[:20]]
    prompt = (
        "Return one JSON object matching the exact schema below. Do not add markdown, headings, or commentary. "
        "Use only the supplied evidence and computed metrics. Never invent salary figures, counts, skills, dates, or claims. "
        "Use only the computed comparable salary metrics. They are normalized to the requested currency and annual period when available. "
        "If comparable_postings is zero, recommend no numeric salary band. "
        "Each insight must state the number of supporting postings, no more than the dataset count. Treat extracted skills as approximate. "
        "Confidence rubric: High only for direct computed facts or patterns supported by at least 20% of postings; "
        "Medium for a pattern supported by at least 10% or consistent across multiple independent postings; "
        "Low for thinner evidence, keyword-derived findings, or findings affected by missing/inconsistent fields. "
        "Do not label an insight High just because the wording sounds certain.\n"
        f"Required JSON schema: {Narrative.model_json_schema()}\n"
        f"Role: {role}; location: {location}; fewer than 10 postings after broadening: {insufficient}.\n"
        f"Preferred currency: {target_currency}. Computed metrics: {metrics}\nBatch findings to merge (if any): {batch_analyses or []}\nEvidence sample (up to 20 of {len(postings)} postings): {evidence}"
    )
    try:
        narrative = get_structured_model(Narrative).invoke(prompt)
    except Exception:
        # One bounded fallback to another currently available free model route.
        retry_prompt = prompt + "\nReminder: output the required JSON fields exactly; no title-only response."
        narrative = get_structured_model(Narrative, model="openrouter/free").invoke(retry_prompt)
    brief = {"role": role, "location": location, "summary": narrative.summary, "insights": [i.model_dump() for i in narrative.insights], "recommendations": {"title": narrative.recommended_title, "salary_band": narrative.salary_recommendation, "skills": narrative.skills_to_highlight}, "hiring_outlook": {"label": narrative.hiring_outlook, "reason": narrative.outlook_reason}, "metrics": metrics, "run_notes": {"postings_analyzed": len(postings), "insufficient_postings_after_two_broadenings": insufficient, "salary_comparability_note": metrics["data_note"], "confidence_rubric": {"high": "direct computed facts or patterns supported by at least 20% of postings", "medium": "pattern supported by at least 10% or consistent across multiple independent postings", "low": "thin evidence, keyword-derived findings, or findings affected by missing or inconsistent fields"}}}
    return brief

def brief_markdown(brief: dict) -> str:
    rec = brief["recommendations"]
    comp = brief["metrics"]["compensation"]
    salary_range = "Not enough comparable data"
    if comp.get("median") is not None:
        salary_range = f"Median {comp['median']:,.0f} {comp['currency']}/year; middle 50% {comp['middle_50_min']:,.0f}–{comp['middle_50_max']:,.0f} {comp['currency']}/year" if comp.get("middle_50_min") is not None else f"Median {comp['median']:,.0f} {comp['currency']}/year"
    lines = [f"# Talent Market Brief: {brief['role']} in {brief['location']}", "", "## Summary", brief["summary"], "", "## Market snapshot", f"- Postings analyzed: {brief['metrics']['posting_count']}", f"- Posted in last 30 days: {brief['metrics']['postings_last_30_days']}", f"- Salary disclosure share: {comp['disclosure_share']:.0%}", f"- Comparable salary postings: {comp.get('comparable_postings', 0)}", f"- Annual salary range: {salary_range}", f"- Top employers: {brief['metrics']['top_employers']}", f"- Top skills (approximate counts): {brief['metrics']['top_skills']}", "", "## Insights"]
    lines.extend([f"- [{i['confidence']} confidence; {i['postings_behind']} postings] {i['finding']}" for i in brief["insights"]])
    currency = brief["run_notes"].get("preferred_currency")
    lines += ["", "## Recommendations", f"- Suggested title: {rec['title']}", f"- Salary: {rec['salary_band']}", f"- Skills: {', '.join(rec['skills'])}", "", "## Hiring outlook", f"{brief['hiring_outlook']['label']}: {brief['hiring_outlook']['reason']}", "", "## Run notes", f"Postings analyzed: {brief['run_notes']['postings_analyzed']}"]
    if currency:
        lines.append(f"Preferred currency: {currency} (used for annual salary normalization when a reference rate is available).")
    lines.append(brief["run_notes"]["salary_comparability_note"])
    lines.append("Confidence guide: High means direct computed evidence or support from at least 20% of postings; Medium means at least 10% or consistent evidence across multiple postings; Low means thin, keyword-derived, or incomplete evidence.")
    return "\n".join(lines) + "\n"
