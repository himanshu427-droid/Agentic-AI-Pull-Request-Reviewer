import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing setting: {name}")
    return value


APP_ID = int(required("GITHUB_APP_ID"))
PRIVATE_KEY = Path(required("GITHUB_PRIVATE_KEY_PATH")).expanduser().read_text()
WEBHOOK_SECRET = required("GITHUB_WEBHOOK_SECRET")
GROQ_API_KEY = required("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL")
DATABASE_URL = required("DB_URL")
REDIS_URL = required("REDIS_URL")


ACTIONS = {"opened", "reopened", "synchronyze"}

