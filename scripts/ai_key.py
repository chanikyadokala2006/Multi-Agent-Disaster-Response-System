"""Saves the AI key in the .env file and checks that every model can use a tool. 

Mac and Linux: bash start.sh key. Windows: start.bat key

The key is typed without being shown, stays on this computer and is never written to the logs.
"""
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
START = "start.bat" if os.name == "nt" else "bash start.sh"


def save(name: str, value: str) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.is_file() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != name] + [f"{name}={value}"]
    ENV.touch(mode=0o600)
    ENV.chmod(0o600)  # only this user can read it
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    key = getpass.getpass("Paste your AI key and press Return (nothing will show; leave empty to test the saved key): ").strip()
    if key:
        if any(c.isspace() for c in key):
            print("That does not look like a key: it has spaces in it. Nothing was saved.")
            return 1
        save("AI_API_KEY", key)
        os.environ["AI_API_KEY"] = key
        print("Saved in the .env file on this computer.")
    sys.path.insert(0, str(ROOT / "backend"))
    from app.agents.llm import BadAnswer, ModelDown, Tool, _work, chat
    from app.config import settings
    if not settings.AI_ENABLED:
        print("No key is saved yet.")
        return 1
    working = 0
    for model in settings.AI_MODELS:
        look = Tool("read_water_level", "The water level now.", lambda: {"water_level_m": 1.9})
        say = Tool("answer", "Give the level.", None, {"level": {"type": "string"}})
        try:
            answer, used = _work("You are a test. Use the tools.", "What is the water level?", [look, say],
                                 lambda m, t, c, model=model: chat(m, t, c, False, model))
            good = used == ["read_water_level"] and "1.9" in answer["level"]
            working += good
            print(f"{'OK  ' if good else 'ODD '} {model} used {used or 'no tool'} and answered: {answer['level'][:80]}")
        except (ModelDown, BadAnswer) as error:
            print(f"FAIL {model}: {error}")
    print(f"{working} of {len(settings.AI_MODELS)} models work. " + (f"Now run: {START}" if working else "The app still works with its rules."))
    return 0 if working else 1


if __name__ == "__main__":
    sys.exit(main())
