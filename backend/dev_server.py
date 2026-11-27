"""Run the whole app on a laptop with no keys and no GPU: SQLite, local files, fake GPU,
and (only if no language model is configured) a scripted stand-in. Never use in production."""
import os
os.environ.setdefault("DATABASE_URL", "sqlite:///./dev.db")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("GPU_BACKEND", "fake")
os.environ.setdefault("INLINE_JOBS", "true")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("SECRET_KEY", "dev-only")
os.environ.setdefault("WEB_DIR", os.path.join(os.path.dirname(__file__), "..", "web"))
import uvicorn  # noqa: E402
from app.main import app  # noqa: E402

from app.ai import llm  # noqa: E402
if not llm.targets("reasoning"):
    from app.ai.client import set_claude
    from tests.fakes import FakeClaude
    set_claude(FakeClaude())
    print("No language model configured: using the scripted stand-in. Set GROQ_API_KEY (free) or OLLAMA_MODEL to use a real one.")
else:
    print("Language models:", llm.describe())

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
