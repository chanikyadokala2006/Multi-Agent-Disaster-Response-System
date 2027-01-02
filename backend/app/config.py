import os
from pathlib import Path



def read_env_file(path: Path) -> None:
    """Load NAME=value lines from the .env file. Values already set in the environment win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, found, value = line.strip().partition("=")
        if found and not name.startswith("#"):
            os.environ.setdefault(name.removeprefix("export ").strip(), value.strip().strip("\"'"))


read_env_file(Path(__file__).resolve().parents[2] / ".env")

# provider: (address, models that share the work, calls a minute for each model, reasoning effort)
# Checked in December 2026. Free limits and model names change often. Groq then allowed 100 calls a day for each model.
AI_PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b", 6, "low"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash", 8, "low"),
    "custom": ("", "", 30, "")}


class Settings:
    PROJECT_NAME: str = "Multi-Agent Disaster Response System"
    VERSION: str = "7.0.0"
    API_PREFIX: str = "/api"
    # DESIGN GUESS: SQLite is the default so the demo runs with nothing to install.
    # docker-compose.yml sets DATABASE_URL to PostgreSQL, as in Chapter 3.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", "sqlite:///" + str(Path(__file__).resolve().parents[1] / "disaster.db"))
    # Password of the four demo accounts. Change it before showing the app on a shared network.
    DEMO_PASSWORD: str = os.getenv("DEMO_PASSWORD", "demo1234")
    RETENTION_DAYS: int = int(os.getenv("RETENTION_DAYS", "30"))
    ROADS_FILE: Path = Path(os.getenv("ROADS_FILE", Path(__file__).resolve().parents[1] / "data" / "roads.json"))
    WEATHER_URL: str = os.getenv("WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
    # How often the app looks for disasters by itself. 0 turns it off.
    DETECT_MINUTES: float = float(os.getenv("DETECT_MINUTES", "5"))
    # RSS feeds and keywords, separated by commas. Only items with a keyword are kept.
    NEWS_FEEDS: list[str] = [f.strip() for f in os.getenv(
        "NEWS_FEEDS", "https://www.gdacs.org/xml/rss_7d.xml").split(",") if f.strip()]
    NEWS_KEYWORDS: list[str] = [w.strip() for w in os.getenv("NEWS_KEYWORDS", "India").split(",") if w.strip()]
    # AI agents. Without a key the fixed rules do all the work.
    AI_API_KEY: str = os.getenv("AI_API_KEY", "").strip()
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "groq").strip().lower()
    _address, _models, _calls, _effort = AI_PROVIDERS.get(AI_PROVIDER, AI_PROVIDERS["custom"])
    AI_BASE_URL: str = os.getenv("AI_BASE_URL", "").strip() or _address
    AI_MODELS: list[str] = [m.strip() for m in (os.getenv("AI_MODEL", "") or _models).split(",") if m.strip()]
    AI_EFFORT: str = os.getenv("AI_EFFORT", _effort).strip()
    AI_CALLS_PER_MINUTE: int = int(os.getenv("AI_CALLS_PER_MINUTE", "") or _calls)
    AI_NAME: str = {"groq": "Groq", "gemini": "Google Gemini"}.get(AI_PROVIDER, "a custom AI service")
    AI_ENABLED: bool = bool(AI_API_KEY and AI_BASE_URL and AI_MODELS)
    FRONTEND_DIST: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"


settings = Settings()
