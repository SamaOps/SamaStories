"""Shared helpers (errors, JSON parsing, schema validation) and the Anthropic Messages API client.

* Structured outputs (output_config.format) when the model supports it, with a plain-JSON fallback.
* Every answer is validated against the same JSON schema before the app trusts it.
* Errors are mapped to a small set of codes the UI knows how to explain.
"""
import base64
import json
import re
import anthropic
from ..config import get_settings


class AIError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def parse_json(text: str):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if starts:
        s = min(starts)
        e = max(text.rfind("}"), text.rfind("]"))
        if e > s:
            try:
                return json.loads(text[s:e + 1])
            except json.JSONDecodeError:
                pass
    raise AIError("invalid_json", "Claude's answer was not valid JSON.")


def validate(value, schema: dict, path: str = "$"):
    """Small JSON-schema subset validator (type, properties, required, items, anyOf). Raises AIError."""
    if "anyOf" in schema:
        for sub in schema["anyOf"]:
            try:
                validate(value, sub, path)
                return
            except AIError:
                continue
        raise AIError("invalid_json", f"{path}: no allowed shape matched")
    t = schema.get("type")
    ok = {"object": isinstance(value, dict), "array": isinstance(value, list), "string": isinstance(value, str),
          "boolean": isinstance(value, bool), "integer": isinstance(value, int) and not isinstance(value, bool),
          "number": isinstance(value, (int, float)) and not isinstance(value, bool), "null": value is None}
    if t and not ok.get(t, True):
        raise AIError("invalid_json", f"{path}: expected {t}")
    if t == "object":
        for k in schema.get("required", []):
            if k not in value:
                raise AIError("invalid_json", f"{path}: missing {k}")
        for k, sub in schema.get("properties", {}).items():
            if k in value:
                validate(value[k], sub, f"{path}.{k}")
    if t == "array" and "items" in schema:
        for i, v in enumerate(value):
            validate(v, schema["items"], f"{path}[{i}]")


def image_block(jpeg: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}}


class AnthropicClient:
    name = "anthropic"

    def __init__(self):
        s = get_settings()
        if not s.anthropic_api_key:
            raise AIError("unavailable", "No Anthropic API key is configured.")
        self.client = anthropic.Anthropic(api_key=s.anthropic_api_key, timeout=s.claude_timeout_s, max_retries=2)

    def json(self, *, system: str, content: list | str, schema: dict, model: str, max_tokens: int = 6000) -> dict:
        messages = [{"role": "user", "content": content}]
        try:
            resp = self.client.messages.create(model=model, max_tokens=max_tokens, system=system, messages=messages,
                                               output_config={"format": {"type": "json_schema", "schema": schema}})
        except anthropic.BadRequestError as e:
            if "output_config" not in str(e) and "format" not in str(e) and "schema" not in str(e):
                raise AIError("bad_request", str(e))
            # model without structured outputs: ask for JSON in words and validate ourselves
            hint = "\n\nReply with only one JSON value matching this JSON schema, no other text:\n" + json.dumps(schema)
            if isinstance(content, str):
                messages = [{"role": "user", "content": content + hint}]
            else:
                messages = [{"role": "user", "content": [*content, {"type": "text", "text": hint}]}]
            resp = self._create(model, max_tokens, system, messages)
        except anthropic.RateLimitError:
            raise AIError("rate_limited", "Claude is busy. Try again in a minute.")
        except anthropic.AuthenticationError:
            raise AIError("unavailable", "The Anthropic API key was rejected.")
        except anthropic.APITimeoutError:
            raise AIError("timeout", "Claude took too long. Try again.")
        except anthropic.APIError as e:
            raise AIError("upstream_error", str(e))
        if resp.stop_reason == "refusal":
            raise AIError("refused", "Claude declined this request.")
        if resp.stop_reason == "max_tokens":
            raise AIError("truncated", "Claude's answer was cut short. Try a shorter letter.")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        data = parse_json(text)
        validate(data, schema)
        return data

    def _create(self, model, max_tokens, system, messages):
        try:
            return self.client.messages.create(model=model, max_tokens=max_tokens, system=system, messages=messages)
        except anthropic.RateLimitError:
            raise AIError("rate_limited", "Claude is busy. Try again in a minute.")
        except anthropic.APIError as e:
            raise AIError("upstream_error", str(e))


Claude = AnthropicClient            # backwards-compatible name

_claude = None                      # test/dev override: any object with the same .json() signature


def set_claude(fake) -> None:
    """Tests and the dev server inject a scripted stand-in; llm.call() uses it for every role."""
    global _claude
    _claude = fake
