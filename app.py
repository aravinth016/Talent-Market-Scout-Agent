"""Small Streamlit interface for the Talent Market Scout prototype."""
import json
import html
import sys
import uuid
from pathlib import Path

import streamlit as st
from langgraph.types import Command

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from talent_market_scout.graph import VAGUE_LOCATIONS, VAGUE_ROLES, build_graph
from talent_market_scout.memory import get_saved_currency, preferences_db_path
from langgraph.store.sqlite import SqliteStore


@st.cache_resource
def get_runtime():
    # Keep the SQLite store and graph alive across Streamlit script reruns so
    # interrupted LangGraph threads can be resumed by the UI.
    store_context = SqliteStore.from_conn_string(str(preferences_db_path()))
    store = store_context.__enter__()
    store.setup()
    return store_context, store, build_graph(store)


def accept_result(result):
    if result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value
        st.session_state.pending = payload
        st.session_state.phase = payload.get("type", "clarification")
    else:
        st.session_state.pending = None
        st.session_state.result = result
        st.session_state.phase = "complete"


def resume_graph(resume_value):
    if "role" in resume_value:
        st.session_state.role = resume_value["role"]
    if "location" in resume_value:
        st.session_state.location = resume_value["location"]
    _, _, graph = get_runtime()
    config = {"configurable": {"thread_id": st.session_state.thread_id}}
    context = {"user_id": "local-user"}
    with st.spinner("Working on your market brief…"):
        result = graph.invoke(Command(resume=resume_value), config=config, context=context)
    accept_result(result)


def reset_search():
    for key in (
        "phase", "result", "pending", "thread_id", "role", "location",
        "country", "currency", "jobs_page",
    ):
        st.session_state.pop(key, None)


def back_to_search_form():
    # Preserve the user's request fields so they can edit and resubmit them.
    for key in ("phase", "result", "pending", "thread_id", "jobs_page"):
        st.session_state.pop(key, None)


st.set_page_config(page_title="Talent Market Scout", page_icon="🔎", layout="wide")
st.markdown("""
<style>
.stButton > button, .stFormSubmitButton > button {
    border-radius: 9px;
    font-weight: 600;
    min-height: 2.55rem;
    transition: all 120ms ease-in-out;
}
.stButton > button:hover, .stFormSubmitButton > button:hover {
    border-color: #2563eb;
    color: #1d4ed8;
}
[data-testid="stBaseButton-primary"] {
    box-shadow: 0 2px 5px rgba(37, 99, 235, 0.18);
}
</style>
""", unsafe_allow_html=True)
st.title("Talent Market Scout")
st.caption("Explore job postings and build a concise talent-market brief.")

store_context, store, graph = get_runtime()
if "phase" not in st.session_state:
    st.session_state.phase = "idle"
if "result" not in st.session_state:
    st.session_state.result = None
if "pending" not in st.session_state:
    st.session_state.pending = None

if st.session_state.phase == "idle":
    st.markdown("### Understand the talent market before you hire")
    st.write(
        "Talent Market Scout researches job postings for a role and location, then prepares a concise market brief "
        "to help hiring teams understand current demand, active employers, posting activity, and commonly requested skills."
    )
    how_role, how_search, how_results = st.columns(3)
    how_role.markdown("**1 · Describe the role**  \nEnter a job title and location. If the request is broad, the agent asks for more detail.")
    how_search.markdown("**2 · Review the search**  \nCheck or edit the proposed search query before postings are fetched.")
    how_results.markdown("**3 · Explore the findings**  \nRead the market brief, then open individual job listings and source links.")
    st.markdown("---")
    st.markdown("### Start your search")
    saved_currency = get_saved_currency(store, "local-user") or "INR"
    with st.form("search_request"):
        role = st.text_input("Job role", value=st.session_state.get("role", ""), placeholder="e.g. AI Engineer")
        location = st.text_input("City or location", value=st.session_state.get("location", ""), placeholder="e.g. Chennai")
        country = st.text_input("Country code", value=st.session_state.get("country", "in"), max_chars=2)
        currency = st.text_input("Preferred currency", value=st.session_state.get("currency", saved_currency), max_chars=3, help="Remembered for future use; salary amounts are not converted.")
        search_depth = st.radio(
            "Search depth",
            ["Quick — up to 100 postings", "Full — up to 250 postings"],
            horizontal=True,
            help="Quick mode uses fewer Adzuna pages and skips parallel batch analysis. Full mode keeps the complete analysis path.",
        )
        start = st.form_submit_button("Plan my search", type="primary", use_container_width=True)

    if start:
        if not role.strip() or not location.strip():
            st.error("Enter both a job role and a location.")
        elif len(currency.strip()) != 3 or not currency.strip().isalpha():
            st.error("Enter a three-letter currency code, such as INR, USD, or GBP.")
        else:
            st.session_state.thread_id = str(uuid.uuid4())
            st.session_state.role = role.strip()
            st.session_state.location = location.strip()
            st.session_state.country = country.strip().lower() or "in"
            st.session_state.currency = currency.strip().upper()
            config = {"configurable": {"thread_id": st.session_state.thread_id}}
            context = {"user_id": "local-user"}
            initial_state = {
                "role": st.session_state.role,
                "location": st.session_state.location,
                "country": st.session_state.country,
                "currency": st.session_state.currency,
                "clarifications": [],
                "max_pages": 2 if search_depth.startswith("Quick") else 5,
            }
            try:
                with st.spinner("Checking your request and planning the search…"):
                    result = graph.invoke(initial_state, config=config, context=context)
                accept_result(result)
                st.rerun()
            except Exception as exc:
                st.error(f"Search could not start: {exc}")

if st.session_state.phase == "clarification":
    payload = st.session_state.pending or {}
    questions = payload.get("questions", [])
    st.subheader("A little more detail")
    combined = " ".join(questions).lower()
    asks_specific_role = "kind of" in combined or "job title" in combined
    asks_specific_city = "city or metro" in combined or "specific city" in combined
    if asks_specific_role:
        st.warning(
            f"“{st.session_state.role}” is too broad. Enter a specific job title below, "
            "such as Software Engineer. The search will wait until you provide one."
        )
    if asks_specific_city:
        st.warning(
            f"“{st.session_state.location}” is too broad. Enter a city or metro area below, "
            "such as Chennai. The search will wait until you provide one."
        )
    if not questions:
        st.info("Please add more detail before the agent searches.")
    with st.form("clarification"):
        answers = {}
        if asks_specific_role:
            answers["role"] = st.text_input(
                "Specific job title (required)",
                placeholder="For example: Software Engineer or AI Engineer",
            )
        if asks_specific_city:
            answers["location"] = st.text_input(
                "City or metro area (required)",
                placeholder="For example: Chennai",
            )
        if not answers:
            answers["role"] = st.text_input("Clarify the job role", placeholder="Enter a more specific job title")
        submitted = st.form_submit_button("Continue", type="primary", use_container_width=True)
    if submitted:
        role_answer = answers.get("role", "").strip()
        location_answer = answers.get("location", "").strip()
        if asks_specific_role and role_answer.lower() in VAGUE_ROLES:
            st.error("Please enter a specific job title, such as Software Engineer or AI Engineer.")
        elif asks_specific_role and not role_answer:
            st.error("Please enter a specific job title before continuing.")
        elif asks_specific_city and location_answer.lower() in VAGUE_LOCATIONS:
            st.error("Please enter a city or metro area, such as Chennai.")
        elif asks_specific_city and not location_answer:
            st.error("Please enter a city or metro area before continuing.")
        else:
            if "role" in answers:
                answers["role"] = role_answer or st.session_state.role
            if "location" in answers:
                answers["location"] = location_answer or st.session_state.location
            try:
                resume_graph(answers)
                st.rerun()
            except Exception as exc:
                st.error(f"Could not continue: {exc}")
    if st.button("←  Back to search", key="back_from_clarification", use_container_width=True):
        back_to_search_form()
        st.rerun()

if st.session_state.phase == "search_plan_approval":
    payload = st.session_state.pending or {}
    st.subheader("Review the search plan")
    st.write(f"**Role:** {payload.get('role')}  ·  **Location:** {payload.get('location')}  ·  **Country:** {payload.get('country')}")
    with st.form("approve_plan"):
        edited_query = st.text_input("Search query (edit if needed)", value=payload.get("query", ""))
        approve = st.form_submit_button("Approve and fetch postings", type="primary", use_container_width=True)
    if approve:
        if not edited_query.strip():
            st.error("The search query cannot be empty.")
        else:
            try:
                resume_graph({"search_query": edited_query.strip()})
                st.rerun()
            except Exception as exc:
                st.error(f"Search could not complete: {exc}")
    if st.button("←  Back to search", key="back_from_approval", use_container_width=True):
        back_to_search_form()
        st.rerun()

if st.session_state.phase == "complete":
    result = st.session_state.result or {}
    if result.get("error"):
        st.error(f"Search could not complete: {result['error']}")
    else:
        if result.get("brief_markdown"):
            st.markdown(result["brief_markdown"])
            st.download_button(
                "Download brief JSON",
                data=json.dumps(result.get("brief_json", {}), indent=2, ensure_ascii=False),
                file_name="talent_market_brief.json",
                mime="application/json",
            )
        postings = result.get("postings", [])
        if postings and st.button("View job postings", type="primary", use_container_width=True):
            st.session_state.phase = "listings"
            st.session_state.jobs_page = 1
            st.rerun()
        elif not postings:
            st.info("No postings were found for this search.")
    if st.button("＋  New search", key="new_search_brief", type="primary", use_container_width=True):
        reset_search()
        st.rerun()
if st.session_state.phase == "listings":
    result = st.session_state.result or {}
    postings = result.get("postings", [])
    st.subheader(f"Job postings for {st.session_state.role} in {st.session_state.location}")
    st.button("Back to brief", on_click=lambda: st.session_state.update(phase="complete"), key="back_to_brief")
    if postings:
        page_size = 25
        page_count = (len(postings) + page_size - 1) // page_size
        page = min(max(int(st.session_state.get("jobs_page", 1)), 1), page_count)
        first, last = (page - 1) * page_size, min(page * page_size, len(postings))
        st.caption(f"Showing postings {first + 1}–{last} of {len(postings)}")
        for index, posting in enumerate(postings[first:last], start=first + 1):
            title = html.escape(str(posting.get("title") or "Untitled role"))
            employer = html.escape(str(posting.get("employer") or "Employer not listed"))
            location = html.escape(str(posting.get("location") or st.session_state.get("location", "Location not listed")))
            posted_at = html.escape(str(posting.get("posted_at") or "Date not listed"))
            low, high = posting.get("salary_min"), posting.get("salary_max")
            salary_text = ""
            if low is not None or high is not None:
                salary = f"{low if low is not None else '—'} to {high if high is not None else '—'}"
                if posting.get("salary_is_estimated"):
                    salary += " (estimated)"
                source_currency = html.escape(str(posting.get("salary_currency") or ""))
                salary_text = f"<span>Salary: {html.escape(salary)} {source_currency}</span>"
            url = html.escape(str(posting.get("url") or ""), quote=True)
            link = f'<a href="{url}" target="_blank" rel="noopener noreferrer">Open job posting ↗</a>' if url else "<span>Application link unavailable</span>"
            st.markdown(
                f'<div style="padding:8px 0 5px;border-bottom:1px solid #e5e7eb;margin:0 0 3px">'
                f'<div style="font-size:1.06rem;font-weight:650;line-height:1.25">{index}. {title}</div>'
                f'<div style="font-size:.9rem;color:#596579;margin:3px 0 4px">{employer} · {location} · Posted {posted_at} {("· " + salary_text) if salary_text else ""}</div>'
                f'<div style="font-size:.9rem">{link}</div></div>',
                unsafe_allow_html=True,
            )
            if posting.get("description"):
                with st.expander("Show job description"):
                    st.write(posting["description"])
        st.caption(f"Page {page} of {page_count}")
        page_columns = st.columns(page_count + 2)
        if page_columns[0].button("‹", disabled=page == 1, key="postings_page_previous"):
            st.session_state.jobs_page = page - 1
            st.rerun()
        for page_number in range(1, page_count + 1):
            if page_columns[page_number].button(
                str(page_number),
                type="primary" if page_number == page else "secondary",
                key=f"postings_page_{page_number}",
            ):
                st.session_state.jobs_page = page_number
                st.rerun()
        if page_columns[-1].button("›", disabled=page == page_count, key="postings_page_next"):
            st.session_state.jobs_page = page + 1
            st.rerun()
    if st.button("＋  New search", key="new_search_listings", type="primary", use_container_width=True):
        reset_search()
        st.rerun()
