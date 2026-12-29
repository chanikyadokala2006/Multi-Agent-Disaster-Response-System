import os
from pathlib import Path


class Settings:
    PROJECT_NAME: str = "Multi-Agent Disaster Response System"
    VERSION: str = "2.0.0"
    API_PREFIX: str = "/api"
    # DESIGN GUESS: SQLite is the default so the demo runs with nothing to install.
    # docker-compose.yml sets DATABASE_URL to PostgreSQL, as in Chapter 3.
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", "sqlite:///" + str(Path(__file__).resolve().parents[1] / "disaster.db"))
    # Password of the four demo accounts. Change it before showing the app on a shared network.
    DEMO_PASSWORD: str = os.getenv("DEMO_PASSWORD", "demo1234")
    FRONTEND_DIST: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"


settings = Settings()
