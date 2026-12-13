"""OpenRouter-backed chat model for market analysis."""
from langchain_openai import ChatOpenAI
from .config import OPENROUTER_API_KEY, OPENROUTER_MODEL

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

def get_chat_model(temperature: float = 0.0, model: str | None = None) -> ChatOpenAI:
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is missing. Add it to your local .env file.")
    return ChatOpenAI(
        model=model or OPENROUTER_MODEL,
        api_key=OPENROUTER_API_KEY,
        base_url=OPENROUTER_BASE_URL,
        temperature=temperature,
        default_headers={"HTTP-Referer": "https://localhost", "X-Title": "Talent Market Scout"},
    )

def get_structured_model(schema, temperature: float = 0.0, model: str | None = None):
    """Return a JSON-mode model wrapped with local schema validation."""
    return get_chat_model(temperature, model=model).with_structured_output(schema, method="json_mode")
