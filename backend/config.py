import os
from pathlib import Path

from dotenv import load_dotenv

# Meeting text stays on this host even if a developer has tracing enabled globally.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
STORE = (ROOT / os.getenv("STORAGE_DIR", "storage")).resolve()
STORE.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{STORE / 'meetings.sqlite3'}")
OLLAMA = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
EMBED = os.getenv("EMBED_MODEL", "nomic-embed-text")
ORIGINS = os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",")
CPU_THREADS = int(os.getenv("CPU_THREADS", "4"))
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "96")) << 20
MAX_SECONDS = int(os.getenv("MAX_AUDIO_MINUTES", "120")) * 60
MODEL_DIR = Path(os.getenv("WHISPER_MODEL_DIR", STORE / "models"))
