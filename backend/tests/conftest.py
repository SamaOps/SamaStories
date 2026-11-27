import os
import sys
import tempfile

_db = tempfile.mktemp(suffix=".db")
os.environ.update(DATABASE_URL=f"sqlite:///{_db}", INLINE_JOBS="true", GPU_BACKEND="fake", COOKIE_SECURE="false",
                  SECRET_KEY="test", AUTO_MIGRATE="false", SIGNUP_CODE="join", ANTHROPIC_API_KEY="", WEB_DIR="/nonexistent",
                  FONT_PATH=os.environ.get("FONT_PATH", "/tmp/Kalam-Regular.ttf"), PAID_PROVIDERS="")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
