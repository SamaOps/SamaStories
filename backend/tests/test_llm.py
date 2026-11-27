"""The provider client and router, against a simulated OpenAI-compatible server (no real keys or network)."""
import json
import httpx
import pytest
from app.ai import client as aiclient, llm, schemas
from app.ai.client import AIError, image_block
from app.ai.providers import OpenAICompatClient, _unsupported
from app.config import get_settings
from app.models import Project

REWRITE_OK = {"text": "Both hands in the yellow.", "source": "Both hands in the yellow", "why": "the moment"}


def reply(text, finish="stop", **msg):
    return httpx.Response(200, json={"choices": [{"message": {"content": text, **msg}, "finish_reason": finish}]})


def server(handler):
    seen = []

    def h(req):
        body = json.loads(req.content)
        seen.append(body)
        return handler(body, len(seen))
    return httpx.MockTransport(h), seen


def make(name="groq", handler=None, sleeps=None):
    t, seen = server(handler)
    c = OpenAICompatClient(name, "https://example.test/v1", "key", transport=t, sleep=(sleeps.append if sleeps is not None else lambda s: None))
    return c, seen


@pytest.fixture(autouse=True)
def isolate():
    """No scripted stand-in, fresh clients and settings for each test."""
    saved = aiclient._claude
    s = get_settings()
    keep = {k: getattr(s, k) for k in ("llm_reasoning", "llm_fast", "llm_vision", "llm_fallback", "allow_training_providers",
                                       "paid_providers", "groq_api_key", "anthropic_api_key", "gemini_api_key", "ollama_model")}
    aiclient._claude = None
    llm._clients.clear()
    _unsupported.clear()
    yield
    aiclient._claude = saved
    llm._clients.clear()
    for k, v in keep.items():
        setattr(s, k, v)


def test_steps_down_when_json_schema_is_unsupported_and_remembers():
    def h(body, n):
        if body.get("response_format", {}).get("type") == "json_schema":
            return httpx.Response(400, json={"error": "response_format json_schema not supported"})
        assert "JSON schema" in json.dumps(body["messages"][-1])          # schema moved into the prompt
        return reply(json.dumps(REWRITE_OK))
    c, seen = make(handler=h)
    assert c.json(system="s", content="write", schema=schemas.REWRITE, model="m") == REWRITE_OK
    assert c.json(system="s", content="write", schema=schemas.REWRITE, model="m") == REWRITE_OK
    assert [b.get("response_format", {}).get("type") for b in seen] == ["json_schema", "json_object", "json_object"]


def test_strips_thinking_and_code_fences():
    c, _ = make(handler=lambda b, n: reply("<think>let me reason…</think>\n```json\n" + json.dumps(REWRITE_OK) + "\n```"))
    assert c.json(system="s", content="x", schema=schemas.REWRITE, model="m") == REWRITE_OK


def test_repairs_an_answer_that_misses_the_schema():
    c, seen = make(handler=lambda b, n: reply('{"text": "only text"}') if n == 1 else reply(json.dumps(REWRITE_OK)))
    assert c.json(system="s", content="x", schema=schemas.REWRITE, model="m") == REWRITE_OK
    assert "didn't match" in seen[1]["messages"][-1]["content"]


def test_images_become_data_urls():
    c, seen = make(handler=lambda b, n: reply(json.dumps({"ok": True, "problems": [], "fix": ""})))
    c.json(system="s", content=[image_block(b"\xff\xd8jpeg"), {"type": "text", "text": "check"}], schema=schemas.IMAGE_CHECK, model="v")
    part = seen[0]["messages"][1]["content"][0]
    assert part["type"] == "image_url" and part["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_rate_limit_backoff_then_success():
    sleeps = []
    c, _ = make(handler=lambda b, n: httpx.Response(429, headers={"retry-after": "3"}) if n == 1 else reply(json.dumps(REWRITE_OK)), sleeps=sleeps)
    assert c.json(system="s", content="x", schema=schemas.REWRITE, model="m") == REWRITE_OK
    assert sleeps == [3.0]


def test_error_mapping():
    for status, code in [(401, "unavailable"), (404, "unavailable"), (503, "upstream_error")]:
        c, _ = make(handler=lambda b, n, s=status: httpx.Response(s, json={}))
        with pytest.raises(AIError) as e:
            c.json(system="s", content="x", schema=schemas.REWRITE, model="m")
        assert e.value.code == code
    c, _ = make(handler=lambda b, n: reply("{", finish="length"))
    with pytest.raises(AIError) as e:
        c.json(system="s", content="x", schema=schemas.REWRITE, model="m")
    assert e.value.code == "truncated"
    c, _ = make(handler=lambda b, n: reply(None, refusal="I can't help with that."))
    with pytest.raises(AIError) as e:
        c.json(system="s", content="x", schema=schemas.REWRITE, model="m")
    assert e.value.code == "refused"


def test_router_falls_back_when_the_free_quota_runs_out():
    s = get_settings()
    s.llm_fast, s.llm_fallback = "groq:openai/gpt-oss-20b", "ollama:gemma4"
    llm._clients["groq"], _ = make("groq", handler=lambda b, n: httpx.Response(429))
    llm._clients["ollama"], seen = make("ollama", handler=lambda b, n: reply(json.dumps(REWRITE_OK)))
    assert llm.call("fast", system="s", content="x", schema=schemas.REWRITE) == REWRITE_OK
    assert seen[0]["model"] == "gemma4"


def test_privacy_guard_keeps_real_letters_away_from_providers_that_train():
    s = get_settings()
    s.llm_reasoning, s.llm_fallback, s.gemini_api_key = "gemini:gemini-3.8-flash", "", "k"
    llm._clients["gemini"], seen = make("gemini", handler=lambda b, n: reply(json.dumps(REWRITE_OK)))
    real, example = Project(is_example=False), Project(is_example=True)
    with pytest.raises(AIError) as e:
        llm.call("reasoning", system="s", content="x", schema=schemas.REWRITE, project=real)
    assert e.value.code == "provider_trains" and not seen                  # nothing was sent
    with pytest.raises(AIError):                                            # examples too, unless explicitly allowed
        llm.call("reasoning", system="s", content="x", schema=schemas.REWRITE, project=example)
    s.allow_training_providers = True
    assert llm.call("reasoning", system="s", content="x", schema=schemas.REWRITE, project=example) == REWRITE_OK
    with pytest.raises(AIError):                                            # real letters stay blocked
        llm.call("reasoning", system="s", content="x", schema=schemas.REWRITE, project=real)
    s.paid_providers = "gemini"                                             # a paid account doesn't train
    assert llm.call("reasoning", system="s", content="x", schema=schemas.REWRITE, project=real) == REWRITE_OK


def test_defaults_follow_the_configured_key():
    s = get_settings()
    s.llm_reasoning = s.llm_fast = s.llm_vision = s.llm_fallback = ""
    s.anthropic_api_key, s.groq_api_key, s.ollama_model = "", "g", ""
    assert llm.targets("reasoning") == ["groq:openai/gpt-oss-120b"]
    assert llm.targets("vision") == ["groq:qwen/qwen3.8-27b"]
    s.groq_api_key, s.ollama_model = "", "gemma4"
    assert llm.targets("fast") == ["ollama:gemma4"]
    s.ollama_model = ""
    with pytest.raises(AIError) as e:
        llm.call("fast", system="s", content="x", schema=schemas.REWRITE)
    assert e.value.code == "unavailable"
