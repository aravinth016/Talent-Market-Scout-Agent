import json
import uuid
from pathlib import Path

from langgraph.store.sqlite import SqliteStore
from langgraph.types import Command

from .graph import build_graph
from .memory import get_saved_currency, preferences_db_path


def ask_currency(saved_currency: str | None) -> str:
    default = saved_currency or "INR"
    while True:
        prompt = f"Preferred salary currency code [{default}] (Enter keeps it): "
        currency = input(prompt).strip().upper() or default
        if len(currency) == 3 and currency.isalpha():
            return currency
        print("Enter a three-letter currency code, such as INR, USD, or GBP.")


def main():
    print("Talent Market Scout (LangGraph prototype)")
    role = input("Job role: ").strip()
    location = input("City/location: ").strip()
    country = input("Country code [in]: ").strip().lower() or "in"
    if not role or not location:
        print("Enter both a role and a location.")
        return

    user_id = "local-user"
    with SqliteStore.from_conn_string(str(preferences_db_path())) as store:
        store.setup()
        saved_currency = get_saved_currency(store, user_id)
        currency = ask_currency(saved_currency)
        print(f"I’ll remember {currency} as your preferred currency for next time.")

        graph = build_graph(store)
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        context = {"user_id": user_id}
        state = {
            "role": role,
            "location": location,
            "country": country,
            "currency": currency,
            "clarifications": [],
        }
        result = graph.invoke(state, config=config, context=context)
        while result.get("__interrupt__"):
            payload = result["__interrupt__"][0].value
            if payload.get("type") == "search_plan_approval":
                print("\nProposed search plan:")
                print("Role:", payload.get("role"), "| Location:", payload.get("location"), "| Country:", payload.get("country"))
                print("Query:", payload.get("query"))
                edited = input("Press Enter to approve or type an edited search query: ").strip()
                result = graph.invoke(
                    Command(resume={"search_query": edited or payload.get("query")}),
                    config=config,
                    context=context,
                )
            else:
                questions = payload.get("questions", [])
                print("\nI need a little more detail:")
                for question in questions:
                    print("-", question)
                answers = {"role": role, "location": location}
                question_text = " ".join(questions).lower()
                if "kind of" in question_text:
                    answers["role"] = input("Specific job title: ").strip() or role
                if "city or metro" in question_text:
                    answers["location"] = input("City or metro area: ").strip() or location
                result = graph.invoke(Command(resume=answers), config=config, context=context)

        if result.get("error"):
            print("\nAgent could not complete:", result["error"])
            return
        if result.get("insufficient_postings"):
            print("\nNote: fewer than 10 unique postings after two broadened searches; treat findings as limited.")
        if result.get("brief_markdown"):
            print("\n" + result["brief_markdown"])
            samples_dir = Path(__file__).resolve().parents[2] / "samples"
            sample_kind = "ambiguous_request" if result.get("clarifications") else "clear_request"
            output_dir = samples_dir / sample_kind
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "brief.json").write_text(json.dumps(result["brief_json"], indent=2, ensure_ascii=False), encoding="utf-8")
            (output_dir / "brief.md").write_text(result["brief_markdown"], encoding="utf-8")
            (output_dir / "questions_and_answers.json").write_text(json.dumps(result.get("clarifications", []), indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Saved sample run under samples/{sample_kind}/ (brief.json, brief.md, questions_and_answers.json).")


if __name__ == "__main__":
    main()
