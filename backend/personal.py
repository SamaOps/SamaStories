"""Letters to Stories on your own computer: one command, no accounts, no cloud storage.

    make personal            (or: cd backend && python personal.py)

Everything stays in one folder (default: ./my-stories next to this repository): a SQLite database and the
pictures, clips and films as plain files. Language model and GPU settings come from .env in the repository root
(copy .env.personal.example). Opens on http://127.0.0.1:8000 and only listens on this computer.
"""
import os
import secrets
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load_env(path: str) -> None:
    """KEY=VALUE lines; values already in the environment win. Inline ' #' comments are ignored."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        if v:
            os.environ.setdefault(k.strip(), v)


load_env(os.path.join(ROOT, ".env"))
DATA = os.path.abspath(os.path.expanduser(os.environ.get("DATA_DIR", os.path.join(ROOT, "my-stories"))))
os.makedirs(DATA, exist_ok=True)

key_file = os.path.join(DATA, ".secret_key")
if not os.path.exists(key_file):
    with open(key_file, "w") as f:
        f.write(secrets.token_urlsafe(48))

font = os.path.join(DATA, "Kalam-Regular.ttf")
if not os.environ.get("FONT_PATH") and not os.path.exists(font):
    try:
        print("Downloading the handwriting font (Kalam, Open Font Licence) once…")
        urllib.request.urlretrieve("https://raw.githubusercontent.com/google/fonts/main/ofl/kalam/Kalam-Regular.ttf", font)
    except Exception as e:  # the app still works; films fall back to a plain font
        print(f"Couldn't download the font ({e}). Films will use a plain font until FONT_PATH is set.")

import shutil  # noqa: E402
if not shutil.which("ffmpeg"):                        # films need ffmpeg; use the copy bundled with imageio-ffmpeg if there's no system one
    try:
        import imageio_ffmpeg
        bindir = os.path.join(DATA, "bin")
        os.makedirs(bindir, exist_ok=True)
        link = os.path.join(bindir, "ffmpeg")
        if not os.path.exists(link):
            os.symlink(imageio_ffmpeg.get_ffmpeg_exe(), link)
        os.environ["PATH"] = bindir + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        print("ffmpeg isn't installed, so films can't be made. Install it (brew install ffmpeg) or: pip install imageio-ffmpeg")

for k, v in {
    "PERSONAL_MODE": "true",
    "JOB_RUNNER": "thread",
    "DATABASE_URL": f"sqlite:///{os.path.join(DATA, 'stories.db')}",
    "STORAGE_BACKEND": "local",
    "LOCAL_STORAGE_DIR": os.path.join(DATA, "files"),
    "REDIS_URL": "",
    "GPU_BACKEND": "fake",
    "COOKIE_SECURE": "false",
    "SECRET_KEY": open(key_file).read().strip(),
    "WEB_DIR": os.path.join(ROOT, "web"),
    "FONT_PATH": font,
    "PHOTO_RETENTION_DAYS_AFTER_APPROVAL": "3650",
}.items():
    os.environ.setdefault(k, v)

sys.path.insert(0, HERE)
import uvicorn  # noqa: E402
from app.main import app  # noqa: E402
from app.ai import llm  # noqa: E402

if not llm.targets("reasoning"):
    from app.ai.client import set_claude
    from tests.fakes import FakeClaude
    set_claude(FakeClaude())
    print("\n!! No language model is set, so a scripted stand-in will answer (fine for a look around, useless for real letters).\n"
          "   Put GROQ_API_KEY=... (free at console.groq.com) in .env and restart.\n")
else:
    print("Language models:", {r: [t["target"] for t in ts] for r, ts in llm.describe().items()})
print(f"Pictures and film: {os.environ['GPU_BACKEND']}{' (placeholders only; see docs/FREE_GPU.md)' if os.environ['GPU_BACKEND'] == 'fake' else ''}")
print(f"Your stories are kept in {DATA}")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Open http://127.0.0.1:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port)
