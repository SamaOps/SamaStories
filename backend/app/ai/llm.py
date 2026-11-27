"""Model routing: which provider and model answers each kind of call, with fallbacks and a privacy guard.

Roles
  reasoning  understand the letter, write the postcards, check faithfulness       (needs the strongest model)
  fast       rewrite one card, picture briefs, motion directions                  (cheaper/faster is fine)
  vision     check generated images; picture briefs that include a photo          (must accept images)

Each role is "provider:model", e.g. LLM_REASONING=groq:openai/gpt-oss-120b. LLM_FALLBACK lists models to try,
in order, when the primary is rate-limited or down (e.g. "ollama:gemma4").

Privacy guard: providers whose free tier trains on what it is sent (Gemini free, Mistral free, OpenRouter free)
are used only for invented example stories, and only when ALLOW_TRAINING_PROVIDERS=true. Mark an account as
paid (no training) with PAID_PROVIDERS=gemini,mistral.
"""
from dataclasses import dataclass
from ..config import get_settings
from . import client as _client
from .client import AIError, AnthropicClient
from .providers import OpenAICompatClient

ROLES = ("reasoning", "fast", "vision")
FAILOVER = {"rate_limited", "unavailable", "timeout", "upstream_error"}


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_setting: str
    free_tier_trains: bool
    local: bool = False


def _providers() -> dict[str, Provider]:
    s = get_settings()
    return {
        "groq": Provider("groq", "https://api.groq.com/openai/v1", "groq_api_key", False),
        "gemini": Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini_api_key", True),
        "mistral": Provider("mistral", "https://api.mistral.ai/v1", "mistral_api_key", True),
        "openrouter": Provider("openrouter", "https://openrouter.ai/api/v1", "openrouter_api_key", True),
        "ollama": Provider("ollama", s.ollama_base_url, "", False, local=True),
        "openai_compat": Provider("openai_compat", s.openai_compat_base_url, "openai_compat_api_key", False, local=True),
        "anthropic": Provider("anthropic", "", "anthropic_api_key", False),
    }


def trains(provider: str) -> bool:
    p = _providers().get(provider)
    paid = {x.strip() for x in get_settings().paid_providers.split(",") if x.strip()}
    return bool(p and p.free_tier_trains and provider not in paid)


def defaults() -> dict[str, str]:
    """Sensible choices from whichever key is configured."""
    s = get_settings()
    if s.anthropic_api_key:
        return {"reasoning": f"anthropic:{s.model_reasoning}", "fast": f"anthropic:{s.model_fast}", "vision": f"anthropic:{s.model_fast}"}
    if s.groq_api_key:
        return {"reasoning": "groq:openai/gpt-oss-120b", "fast": "groq:openai/gpt-oss-20b", "vision": "groq:qwen/qwen3.8-27b"}
    if s.openai_compat_base_url:
        return {r: f"openai_compat:{s.openai_compat_model}" for r in ROLES}
    if s.ollama_model:
        return {r: f"ollama:{s.ollama_model}" for r in ROLES}
    return {}


def targets(role: str) -> list[str]:
    s = get_settings()
    primary = {"reasoning": s.llm_reasoning, "fast": s.llm_fast, "vision": s.llm_vision}[role] or defaults().get(role, "")
    chain = [primary] + [x.strip() for x in s.llm_fallback.split(",") if x.strip()]
    out = []
    for t in chain:
        if t and ":" in t and t not in out:
            out.append(t)
    return out


_clients: dict[str, object] = {}


def _client_for(provider: str):
    if provider in _clients:
        return _clients[provider]
    p = _providers().get(provider)
    if not p:
        raise AIError("unavailable", f"Unknown AI provider '{provider}'.")
    s = get_settings()
    if provider == "anthropic":
        c = AnthropicClient()
    else:
        key = getattr(s, p.key_setting, "") if p.key_setting else ""
        if not p.local and not key:
            raise AIError("unavailable", f"No API key is configured for {provider}.")
        if not p.base_url:
            raise AIError("unavailable", f"No address is configured for {provider}.")
        c = OpenAICompatClient(provider, p.base_url, key, timeout=s.claude_timeout_s)
    _clients[provider] = c
    return c


def allowed(provider: str, project) -> bool:
    if not trains(provider):
        return True
    return bool(get_settings().allow_training_providers and project is not None and getattr(project, "is_example", False))


def call(role: str, *, system: str, content, schema: dict, max_tokens: int = 6000, project=None) -> dict:
    if _client.__dict__.get("_claude") is not None:                 # scripted stand-in (tests, dev server)
        return _client._claude.json(system=system, content=content, schema=schema, model=role, max_tokens=max_tokens)
    chain = targets(role)
    if not chain:
        raise AIError("unavailable", "No AI model is configured. Set GROQ_API_KEY, OLLAMA_MODEL or another provider.")
    blocked, last = [], None
    for t in chain:
        provider, model = t.split(":", 1)
        if not allowed(provider, project):
            blocked.append(provider)
            continue
        try:
            return _client_for(provider).json(system=system, content=content, schema=schema, model=model, max_tokens=max_tokens)
        except AIError as e:
            last = e
            if e.code not in FAILOVER:
                raise
    if last:
        raise last
    raise AIError("provider_trains", f"The configured model ({', '.join(blocked)}) trains on what it's sent on its free tier, so it's only "
                                     "used for invented example stories. Configure Groq or a self-hosted model for real letters.")


def describe() -> dict:
    return {r: [{"target": t, "trainsOnFreeTier": trains(t.split(":", 1)[0])} for t in targets(r)] for r in ROLES}
