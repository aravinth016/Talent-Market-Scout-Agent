from pathlib import Path

from langgraph.store.sqlite import SqliteStore


def preferences_db_path() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    data_dir = project_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "preferences.sqlite"


def preference_namespace(user_id: str) -> tuple[str, str, str]:
    return ("talent_market_scout", user_id, "preferences")


def get_saved_currency(store: SqliteStore, user_id: str) -> str | None:
    item = store.get(preference_namespace(user_id), "currency")
    if item and isinstance(item.value, dict):
        code = item.value.get("code")
        if isinstance(code, str) and len(code) == 3:
            return code.upper()
    return None
