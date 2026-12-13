from typing import Any, TypedDict, Annotated
from dataclasses import dataclass
import operator
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt, Send
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from .jobs_api import AdzunaError, search_adzuna_postings
from .llm import get_chat_model
from .normalize import normalize_and_deduplicate
from .memory import preference_namespace

VAGUE_ROLES = {
    "engineer", "developer", "analyst", "designer", "manager", "scientist",
    "consultant", "specialist", "technician", "architect", "intern",
    "researcher", "accountant", "marketer",
}
VAGUE_LOCATIONS = {
    "texas", "california", "india", "usa", "united states", "united kingdom",
    "uk", "england", "scotland", "canada", "australia", "europe",
}

@dataclass
class ScoutContext:
    user_id: str

class ScoutState(TypedDict, total=False):
    currency: str
    role: str
    location: str
    country: str
    seniority: str | None
    remote: str | None
    clarifications: list[dict[str, str]]
    title_variants: list[str]
    raw_postings: list[dict[str, Any]]
    postings: list[dict[str, Any]]
    duplicate_count: int
    error: str | None
    search_query: str
    search_history: list[dict[str, Any]]
    search_attempt: int
    max_pages: int
    insufficient_postings: bool
    brief_json: dict
    brief_markdown: str
    batch_analyses: Annotated[list[dict[str, Any]], operator.add]
    api_total_count: int
    pages_fetched: int

def request_is_clear(state: ScoutState) -> bool:
    role = state.get("role", "").strip().lower()
    location = state.get("location", "").strip().lower()
    return bool(role and location and role not in VAGUE_ROLES and location not in VAGUE_LOCATIONS)

def save_preferences(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    currency = state.get("currency", "").strip().upper()
    if currency:
        runtime.store.put(preference_namespace(runtime.context.user_id), "currency", {"code": currency})
    return {}

def assess_request(state: ScoutState) -> dict:
    return {"error": None}

def route_request(state: ScoutState) -> str:
    return "plan_search" if request_is_clear(state) else "clarify_request"

def clarify_request(state: ScoutState) -> dict:
    questions = []
    original_role = state.get("role", "").strip().lower()
    original_location = state.get("location", "").strip().lower()
    if original_role in VAGUE_ROLES:
        questions.append("What kind of " + state["role"] + " role do you mean?")
    if original_location in VAGUE_LOCATIONS:
        questions.append("Which city or metro area should I search in?")
    answers = interrupt({"questions": questions or ["Please clarify the role and location."], "role": state.get("role"), "location": state.get("location")})
    while True:
        follow_up = []
        role_answer = answers.get("role", state.get("role", "")).strip().lower()
        location_answer = answers.get("location", state.get("location", "")).strip().lower()
        if original_role in VAGUE_ROLES and role_answer in VAGUE_ROLES:
            follow_up.append("Please give a specific job title, such as Software Engineer or AI Engineer.")
        if original_location in VAGUE_LOCATIONS and location_answer in VAGUE_LOCATIONS:
            follow_up.append("Please give a specific city or metro area, such as Chennai.")
        if not follow_up:
            break
        questions.extend(follow_up)
        answers = interrupt({"questions": follow_up, "role": answers.get("role", state.get("role")), "location": answers.get("location", state.get("location"))})
    return {"role": answers.get("role", state.get("role", "")), "location": answers.get("location", state.get("location", "")), "seniority": answers.get("seniority", state.get("seniority")), "clarifications": [{"questions": questions, "answers": answers}]}

def plan_search(state: ScoutState) -> dict:
    role = state["role"].strip()
    variants = [role]
    if state.get("seniority"):
        variants.insert(0, state["seniority"].strip() + " " + role)
    return {"title_variants": variants, "search_query": " OR ".join(variants), "search_attempt": 0, "search_history": []}

def approve_search_plan(state: ScoutState) -> dict:
    decision = interrupt({"type": "search_plan_approval", "role": state.get("role"), "location": state.get("location"), "query": state.get("search_query"), "country": state.get("country", "in")})
    return {"search_query": decision.get("search_query", state.get("search_query")), "search_plan_approved": True}

def fetch_postings(state: ScoutState) -> dict:
    try:
        page_limit = max(1, min(int(state.get("max_pages", 5)), 5))
        approved_query = state.get("search_query", " OR ".join(state["title_variants"]))
        country = state.get("country", "in")
        tool_model = get_chat_model().bind_tools([search_adzuna_postings], tool_choice="required")
        response = tool_model.invoke(
            "Call the search_adzuna_postings tool exactly once. Use the approved query, location, "
            "country, and page limit exactly as supplied; do not broaden or rewrite the approved query.\n"
            f"Approved query: {approved_query}\nLocation: {state['location']}\n"
            f"Country code: {country}\nPage limit: {page_limit}"
        )
        tool_call = next(
            (call for call in response.tool_calls if call.get("name") == "search_adzuna_postings"),
            None,
        )
        if tool_call is None:
            raise AdzunaError("The model did not call the required Adzuna search tool. Try again or change the OpenRouter model.")
        # Keep the human-approved plan authoritative; accept the model's actual
        # tool arguments only when they match the approved role/location.
        tool_args = tool_call.get("args", {})
        if tool_args.get("query") != approved_query or tool_args.get("location") != state["location"]:
            raise AdzunaError("The model changed the approved search query or location. Review the plan and try again.")
        tool_args["country"] = country
        tool_args["page_limit"] = min(int(tool_args.get("page_limit", page_limit)), page_limit)
        data = search_adzuna_postings.invoke(tool_args)
        all_rows = data.get("results", [])
        total = int(data.get("count", 0) or 0)
        pages_fetched = int(data.get("pages_fetched", 0) or 0)
    except Exception as exc:
        if isinstance(exc, AdzunaError):
            message = str(exc)
        else:
            message = f"Jobs API tool call failed: {exc}"
        return {"error": message, "raw_postings": [], "postings": [], "duplicate_count": 0, "api_total_count": 0, "pages_fetched": 0}
    clean, duplicates = normalize_and_deduplicate(all_rows, state.get("country", "in"))
    history = list(state.get("search_history", []))
    history.append({"query": state.get("search_query"), "unique_results": len(clean), "pages_fetched": pages_fetched})
    return {"error": None, "raw_postings": all_rows, "postings": [job.model_dump() for job in clean], "duplicate_count": duplicates, "search_history": history, "api_total_count": total, "pages_fetched": pages_fetched}

def route_volume(state: ScoutState) -> str:
    if state.get("error") or len(state.get("postings", [])) >= 10 or state.get("search_attempt", 0) >= 2:
        return "finish"
    return "broaden_search"

def broaden_search(state: ScoutState) -> dict:
    attempt = state.get("search_attempt", 0) + 1
    role = state.get("role", "").strip()
    lower = role.lower()
    if "ai engineer" in lower:
        query = "AI Engineer OR Machine Learning Engineer OR Applied AI Engineer"
    elif "data analyst" in lower:
        query = "Data Analyst OR Business Analyst"
    elif "software engineer" in lower:
        query = "Software Engineer OR Software Developer"
    else:
        # A second pass loosens the exact phrase by searching the role's main terms.
        query = " ".join(role.split()[-2:])
    if attempt >= 2 and query == state.get("search_query"):
        query = role.split()[-1] if role.split() else role
    return {"search_attempt": attempt, "search_query": query}

def mark_volume(state: ScoutState) -> dict:
    return {"insufficient_postings": len(state.get("postings", [])) < 10 and not state.get("error")}

def dispatch_batch_analysis(state: ScoutState):
    postings = state.get("postings", [])
    if len(postings) <= 200:
        return "generate_brief"
    return [Send("analyze_batch", {"role": state["role"], "location": state["location"], "batch_index": start // 50 + 1, "batch_postings": postings[start:start + 50]}) for start in range(0, len(postings), 50)]

def analyze_batch(state: dict) -> dict:
    from .analysis import analyze_posting_batch
    result = analyze_posting_batch(state["role"], state["location"], state["batch_postings"], state["batch_index"])
    return {"batch_analyses": [result]}

def generate_brief(state: ScoutState) -> dict:
    from .analysis import create_market_brief, brief_markdown
    try:
        brief = create_market_brief(
            state["role"], state["location"], state.get("postings", []),
            state.get("insufficient_postings", False), state.get("batch_analyses", []),
            target_currency=state.get("currency", "INR"),
        )
        brief["run_notes"].update({
            "clarification_questions_and_answers": state.get("clarifications", []),
            "search_queries_and_result_counts": state.get("search_history", []),
            "approved_search_query": state.get("search_query"),
            "preferred_currency": state.get("currency"),
            "assumptions": ["Adzuna result set represents the available sample, not the entire labor market.", "Adzuna salary values are treated as annual and in the searched country's local currency; exchange conversion uses the latest available Frankfurter reference rate when needed.", "Skill counts are keyword-based, canonicalized across spelling variants, and approximate."],
        })
        return {"brief_json": brief, "brief_markdown": brief_markdown(brief), "error": None}
    except Exception as exc:
        return {"error": f"Market analysis failed: {exc}"}

def build_graph(store: BaseStore):
    graph = StateGraph(ScoutState, context_schema=ScoutContext)
    graph.add_node("save_preferences", save_preferences)
    graph.add_node("assess_request", assess_request)
    graph.add_node("clarify_request", clarify_request)
    graph.add_node("plan_search", plan_search)
    graph.add_node("approve_search_plan", approve_search_plan)
    graph.add_node("fetch_postings", fetch_postings)
    graph.add_node("broaden_search", broaden_search)
    graph.add_node("mark_volume", mark_volume)
    graph.add_node("generate_brief", generate_brief)
    graph.add_node("analyze_batch", analyze_batch)
    graph.add_edge(START, "save_preferences")
    graph.add_edge("save_preferences", "assess_request")
    graph.add_conditional_edges("assess_request", route_request, {"clarify_request": "clarify_request", "plan_search": "plan_search"})
    graph.add_edge("clarify_request", "plan_search")
    graph.add_edge("plan_search", "approve_search_plan")
    graph.add_edge("approve_search_plan", "fetch_postings")
    graph.add_conditional_edges("fetch_postings", route_volume, {"broaden_search": "broaden_search", "finish": "mark_volume"})
    graph.add_edge("broaden_search", "fetch_postings")
    graph.add_conditional_edges("mark_volume", dispatch_batch_analysis, {"generate_brief": "generate_brief"})
    graph.add_edge("analyze_batch", "generate_brief")
    graph.add_edge("generate_brief", END)
    return graph.compile(checkpointer=MemorySaver(), store=store)
