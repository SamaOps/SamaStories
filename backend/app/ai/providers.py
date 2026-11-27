"""One client for every OpenAI-compatible chat API: Groq, Gemini, Mistral, OpenRouter, Ollama, vLLM (incl. self-hosted Sarvam).

Same contract as the Anthropic client: .json(system=, content=, schema=, model=, max_tokens=) returns a dict that
has already been validated against the schema. Weaker or older models get progressively more help:
strict JSON-schema mode -> JSON-object mode with the schema in the prompt -> plain text with the schema in the prompt,
plus one repair round if the answer still doesn't match.
"""
import json
import re
import time
import httpx
from .client import AIError, parse_json, validate

THINK = re.compile(r"<think>[\s\S]*?</think>", re.I)
_unsupported: dict[tuple[str, str], int] = {}     # (provider, model) -> first response_format level that works


def _schema_hint(schema: dict) -> str:
    return "\n\nReply with only one JSON value that matches this JSON schema, with no other text:\n" + json.dumps(schema, ensure_ascii=False)


def to_openai_content(content):
    """Our content blocks use the Anthropic shape; convert them to OpenAI chat parts."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content:
        if b.get("type") == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif b.get("type") == "image":
            src = b["source"]
            parts.append({"type": "image_url", "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
    return parts


def _append_text(content, extra: str):
    if isinstance(content, str):
        return content + extra
    return [*content, {"type": "text", "text": extra}]


def _text_of(message: dict) -> str:
    c = message.get("content") or ""
    if isinstance(c, list):
        c = "".join(p.get("text", "") for p in c if isinstance(p, dict))
    return THINK.sub("", c).strip()


class OpenAICompatClient:
    def __init__(self, name: str, base_url: str, api_key: str = "", timeout: float = 180.0, transport=None, sleep=time.sleep):
        self.name = name
        self.sleep = sleep
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        if name == "openrouter":
            headers.update({"HTTP-Referer": "https://sama.example", "X-Title": "Sama Letters to Stories"})
        timeout_config = httpx.Timeout(timeout, connect=10.0) if isinstance(timeout, (int, float)) else timeout
        self.http = httpx.Client(base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_config, transport=transport)

    # ---- HTTP with rate-limit backoff
    def _post(self, body: dict) -> dict:
        waited = 0.0
        for attempt in range(4):
            try:
                r = self.http.post("/chat/completions", json=body)
            except httpx.TimeoutException:
                raise AIError("timeout", f"{self.name} took too long. Try again.")
            except httpx.HTTPError as e:
                raise AIError("unavailable", f"Couldn't reach {self.name}: {e}")
            if r.status_code == 429:
                ra = r.headers.get("retry-after")
                delay = float(ra) if ra and ra.replace(".", "", 1).isdigit() else 2.0 * (2 ** attempt)
                if attempt == 3 or waited + delay > 25:
                    raise AIError("rate_limited", f"{self.name}'s free limit was reached. Try again in a minute.")
                self.sleep(delay)
                waited += delay
                continue
            if r.status_code in (401, 403):
                raise AIError("unavailable", f"{self.name} rejected the API key.")
            if r.status_code == 404:
                raise AIError("unavailable", f"{self.name} doesn't offer the model '{body.get('model')}'.")
            if r.status_code == 400 or r.status_code == 422:
                raise AIError("bad_request", r.text[:500])
            if r.status_code >= 500:
                raise AIError("upstream_error", f"{self.name} had an error ({r.status_code}).")
            return r.json()
        raise AIError("rate_limited", f"{self.name}'s free limit was reached.")

    def _complete(self, model, messages, max_tokens, response_format):
        actual_max = max(max_tokens, 8192) if self.name == "gemini" else max_tokens
        body = {"model": model, "messages": messages, "max_tokens": actual_max, "temperature": 0.4}
        if response_format:
            body["response_format"] = response_format
        data = self._post(body)
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        if msg.get("refusal"):
            raise AIError("refused", "The model declined this request.")
        if choice.get("finish_reason") == "content_filter":
            raise AIError("refused", "The model's safety filter blocked this request.")
        if choice.get("finish_reason") == "length":
            raise AIError("truncated", "The model's answer was cut short. Try a shorter letter.")
        return _text_of(msg)

    def json(self, *, system: str, content, schema: dict, model: str, max_tokens: int = 6000) -> dict:
        user = to_openai_content(content)
        levels = [{"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}, {"type": "json_object"}, None]
        key = (self.name, model)
        last: AIError | None = None
        for lvl in range(_unsupported.get(key, 0), len(levels)):
            rf = levels[lvl]
            u = user if lvl == 0 else to_openai_content(_append_text(content, _schema_hint(schema)))
            messages = [{"role": "system", "content": system}, {"role": "user", "content": u}]
            try:
                text = self._complete(model, messages, max_tokens, rf)
            except AIError as e:
                if e.code == "bad_request" and rf is not None:      # this provider/model doesn't take that format; step down
                    _unsupported[key] = lvl + 1
                    last = e
                    continue
                raise
            try:
                data = parse_json(text)
                validate(data, schema)
                return data
            except AIError as e:                                  # one repair round
                messages += [{"role": "assistant", "content": text[:6000]},
                             {"role": "user", "content": f"That didn't match the required JSON ({e.message}). Reply again with only the corrected JSON." + _schema_hint(schema)}]
                text = self._complete(model, messages, max_tokens, rf)
                data = parse_json(text)
                validate(data, schema)
                return data
        raise last or AIError("bad_request", "The model rejected the request.")
