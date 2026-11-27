"""Runtime configuration. Every value can be set by environment variable (see .env.example)."""
import os
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_web_dir() -> str:
    env = os.environ.get("WEB_DIR")
    if env and os.path.isdir(env):
        return env
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(here, "web"),
        "/srv/web",
        os.path.join(here, "..", "web"),
        os.path.join(os.getcwd(), "web"),
        os.path.join(os.getcwd(), "..", "web"),
    ]
    for c in candidates:
        if os.path.isdir(c):
            return os.path.abspath(c)
    return "/srv/web"


def _default_gpu_url() -> str:
    # Vercel service binding injects GPU_SERVICE_URL; fallback to GPU_URL or local docker service
    return os.environ.get("GPU_SERVICE_URL") or os.environ.get("GPU_URL") or "http://gpu:8080"


def _default_hf_space() -> str:
    # Vercel service binding injects HF_SPACE_SERVICE_URL; fallback to HF_SPACE
    return os.environ.get("HF_SPACE_SERVICE_URL") or os.environ.get("HF_SPACE") or ""


def _default_database_url() -> str:
    env = os.environ.get("DATABASE_URL")
    if env:
        return env
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/stories.db"
    return "postgresql+psycopg://sama:sama@db:5432/sama"


def _default_storage_backend() -> str:
    env = os.environ.get("STORAGE_BACKEND")
    if env:
        return env
    if os.environ.get("VERCEL") and not os.environ.get("AWS_ACCESS_KEY_ID") and not os.environ.get("S3_ACCESS_KEY"):
        return "local"
    return "s3"


def _default_local_storage_dir() -> str:
    env = os.environ.get("LOCAL_STORAGE_DIR")
    if env:
        return env
    if os.environ.get("VERCEL"):
        return "/tmp/storage"
    return "./data"


def _default_job_runner() -> str:
    env = os.environ.get("JOB_RUNNER")
    if env:
        return env
    if os.environ.get("VERCEL") and not os.environ.get("REDIS_URL"):
        return "thread"
    return "rq"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # core
    app_name: str = "Sama Letters to Stories"
    database_url: str = Field(default_factory=_default_database_url)
    redis_url: str = "redis://redis:6379/0"
    secret_key: str = "change-me"                 # signs session cookies
    session_hours: int = 12
    cookie_secure: bool = True
    signup_code: str = ""                         # required to create an account; empty disables sign-up
    web_dir: str = Field(default_factory=_default_web_dir)
    # Personal mode: one person on their own computer. No sign-in, no writer review links, no Redis/S3/Postgres.
    personal_mode: bool = False

    # storage: "s3" (any S3-compatible service; MinIO in docker-compose) or "local" (a folder, for development)
    storage_backend: str = Field(default_factory=_default_storage_backend)
    local_storage_dir: str = Field(default_factory=_default_local_storage_dir)
    s3_endpoint: str | None = "http://minio:9000"
    s3_region: str = "us-east-1"
    s3_bucket: str = "sama-stories"
    s3_access_key: str = "sama"
    s3_secret_key: str = "sama-secret"
    s3_sse: str | None = None                     # e.g. "AES256" on AWS S3

    # privacy
    photo_retention_days_after_approval: int = 30
    max_photo_bytes: int = 15 * 1024 * 1024
    max_music_bytes: int = 25 * 1024 * 1024
    max_video_bytes: int = 200 * 1024 * 1024
    max_video_seconds: int = 20

    # Language models. Each role is "provider:model"; leave empty to pick defaults from whichever key is set.
    # providers: groq | gemini | mistral | openrouter | ollama | openai_compat | anthropic
    llm_reasoning: str = ""
    llm_fast: str = ""
    llm_vision: str = ""
    llm_fallback: str = ""                        # comma-separated, tried in order when the primary is busy or down
    allow_training_providers: bool = False        # let providers that train on free-tier data see INVENTED examples
    paid_providers: str = ""                      # e.g. "gemini,mistral": paid accounts that don't train on your data
    groq_api_key: str = ""
    gemini_api_key: str = ""
    mistral_api_key: str = ""
    openrouter_api_key: str = ""
    ollama_base_url: str = "http://ollama:11434/v1"
    ollama_model: str = ""                        # e.g. "gemma4" to use a local model by default
    openai_compat_base_url: str = ""              # any OpenAI-compatible server you run (vLLM, Sarvam, LM Studio)
    openai_compat_api_key: str = ""
    openai_compat_model: str = ""

    # Claude (Anthropic API), optional
    anthropic_api_key: str = ""
    model_reasoning: str = "claude-opus-5-5"      # understanding, postcards, faithfulness checks
    model_fast: str = "claude-sonnet-5-5"         # rewrites, picture briefs, motion prompts, image checks
    claude_timeout_s: float = 180.0

    # GPU backend: "nvidia_flux" (NVIDIA NIM cloud), "local" (gpu/server.py), "hf_space" (hf_space/app.py) or "fake"
    gpu_backend: str = "fake"
    gpu_url: str = Field(default_factory=_default_gpu_url)
    gpu_token: str = ""
    hf_space: str = Field(default_factory=_default_hf_space)                            # e.g. "sama-foundation/letters-gpu"
    hf_token: str = ""
    gpu_timeout_s: float = 900.0
    nvidia_api_key: str = ""
    nvidia_invoke_url: str = "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux-3-image-klein"
    cosmos_api_key: str = ""
    cosmos_invoke_url: str = "https://ai.api.nvidia.com/v1/cosmos/nvidia/cosmos3-nano"

    # jobs
    inline_jobs: bool = False                     # run jobs in-process, blocking the request (tests only)
    job_runner: str = Field(default_factory=_default_job_runner)  # "rq" (Redis worker) or "thread" (background thread in the app, personal mode)
    auto_migrate: bool = True                     # apply database migrations at start-up
    max_image_check_retries: int = 1


@lru_cache
def get_settings() -> Settings:
    return Settings()
