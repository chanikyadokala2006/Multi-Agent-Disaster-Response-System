import os
from pathlib import Path


class Settings:
    PROJECT_NAME: str = "Multi-Agent Disaster Response System"
    VERSION: str = "3.0.0"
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
    # RSS feeds and keywords, separated by commas. Only items with a keyword are kept.
    NEWS_FEEDS: list[str] = [f.strip() for f in os.getenv(
        "NEWS_FEEDS", "https://www.gdacs.org/xml/rss_7d.xml").split(",") if f.strip()]
    NEWS_KEYWORDS: list[str] = [w.strip() for w in os.getenv("NEWS_KEYWORDS", "India").split(",") if w.strip()]
    FRONTEND_DIST: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"


settings = Settings()
