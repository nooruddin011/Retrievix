"""Hosted language models behind one small interface, tried in order until one answers.

Free tiers run out, so every (provider, model) pair is a *target*. A target that fails is rested for a
while (as long as the provider asks, if it says) and the next one is used. When no target can answer,
``AllTargetsFailed`` is raised and the caller falls back to its offline behaviour.

Error text never contains the API key, the request body or the provider's raw response.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field

import httpx

from ahsr.config import Settings

log = logging.getLogger(__name__)
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
REST_S = {"auth": 600.0, "model": 3600.0, "rejected": 60.0, "rate_limit": 60.0, "timeout": 20.0, "unavailable": 30.0, "empty": 0.0}
MAX_REST_S = 6 * 3600.0


class ProviderError(Exception):
    """``kind``: auth | model | rejected | rate_limit | timeout | unavailable | empty."""

    def __init__(self, kind: str, retry_after: float | None = None):
        super().__init__(kind)
        self.kind, self.retry_after = kind, retry_after


class AllTargetsFailed(Exception):
    pass


def _kind_for_status(status: int) -> str:
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate_limit"
    if status == 408:
        return "timeout"
    if status == 404:                       # unknown or retired model
        return "model"
    if 400 <= status < 500:                 # this request was refused (for example, too large)
        return "rejected"
    return "unavailable"


def _seconds(value) -> float | None:
    """Parse ``Retry-After`` style values: ``12``, ``12.5``, ``"7m12s"``."""
    if value is None:
        return None
    text = str(value).strip().lower()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", text)
    if not m or not any(m.groups()):
        return None
    h, mins, s = (float(g or 0) for g in m.groups())
    return h * 3600 + mins * 60 + s


class GroqProvider:
    """Groq's OpenAI-compatible endpoint, called directly so no extra SDK is needed."""
    name = "groq"

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(headers={"Authorization": f"Bearer {api_key}"}, transport=transport)

    def complete(self, model: str, system: str, prompt: str, max_tokens: int, timeout: float,
                 json_mode: bool = False) -> str:
        body = {"model": model, "max_completion_tokens": max_tokens, "temperature": 0.2,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
        if model.startswith("openai/gpt-oss"):          # reasoning tokens count towards the free quota
            body.update(reasoning_effort="low", include_reasoning=False)
        try:
            r = self._client.post(GROQ_URL, json=body, timeout=timeout)
        except httpx.TimeoutException:
            raise ProviderError("timeout") from None
        except httpx.HTTPError:
            raise ProviderError("unavailable") from None
        if r.status_code != 200:
            raise ProviderError(_kind_for_status(r.status_code), _seconds(r.headers.get("retry-after")))
        try:
            return (r.json()["choices"][0]["message"]["content"] or "").strip()
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("empty") from None


class GeminiProvider:
    """Google Gemini through the official ``google-genai`` SDK."""
    name = "gemini"

    def __init__(self, api_key: str, client=None):
        if client is None:
            from google import genai
            client = genai.Client(api_key=api_key)
        self._client = client

    def complete(self, model: str, system: str, prompt: str, max_tokens: int, timeout: float,
                 json_mode: bool = False) -> str:
        config = {"system_instruction": system, "max_output_tokens": max_tokens,
                  "http_options": {"timeout": int(timeout * 1000)}}
        if json_mode:
            config["response_mime_type"] = "application/json"
        try:
            r = self._client.models.generate_content(model=model, contents=prompt, config=config)
        except Exception as e:                          # SDK errors carry an HTTP status in ``code``
            code = getattr(e, "code", None)
            if isinstance(code, int):
                raise ProviderError(_gemini_kind(code, e), _gemini_retry(e)) from None
            timed_out = isinstance(e, TimeoutError) or "timeout" in type(e).__name__.lower()
            raise ProviderError("timeout" if timed_out else "unavailable") from None
        return (getattr(r, "text", None) or "").strip()


def _gemini_kind(code: int, e: Exception) -> str:
    if code == 400 and "api key" in str(e).lower():     # Google reports a bad key as 400, not 401
        return "auth"
    return _kind_for_status(code)


def _gemini_retry(e: Exception) -> float | None:
    m = re.search(r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)s", str(e))
    return float(m.group(1)) if m else None


@dataclass
class Target:
    provider: object
    model: str
    resting_until: float = 0.0
    last_error: str = ""

    @property
    def name(self) -> str:
        return self.provider.name


@dataclass
class ProviderChain:
    targets: list[Target]
    timeout_s: float = 30.0
    clock: object = time.monotonic
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def complete(self, system: str, prompt: str, max_tokens: int = 800, json_mode: bool = False) -> tuple[str, str]:
        """Return ``(text, provider name)``. ``timeout_s`` bounds the whole attempt, not each target."""
        deadline = self.clock() + self.timeout_s
        for t in self.targets:
            now = self.clock()
            if t.resting_until > now:
                continue
            if deadline - now < 1.0:
                break
            try:
                text = t.provider.complete(t.model, system, prompt, max_tokens, deadline - now, json_mode)
                if not text:
                    raise ProviderError("empty")
            except ProviderError as e:
                rest = min(MAX_REST_S, e.retry_after if e.retry_after is not None else REST_S[e.kind])
                with self._lock:
                    t.resting_until, t.last_error = self.clock() + rest, e.kind
                log.warning("llm %s/%s failed (%s); resting %.0fs", t.name, t.model, e.kind, rest)
                continue
            with self._lock:
                t.last_error = ""
            log.info("llm answered provider=%s model=%s prompt_chars=%d reply_chars=%d",
                     t.name, t.model, len(system) + len(prompt), len(text))
            return text, t.name
        raise AllTargetsFailed("no language model is available right now")

    def status(self) -> list[dict]:
        now = self.clock()
        return [{"provider": t.name, "model": t.model, "available": t.resting_until <= now,
                 "last_error": t.last_error} for t in self.targets]


def build_chain(s: Settings) -> ProviderChain | None:
    """Targets in ``LLM_PROVIDERS`` order, skipping providers without a key. None if nothing is configured."""
    known = {"groq": (s.groq_api_key, s.groq_models, GroqProvider),
             "gemini": (s.gemini_api_key, s.gemini_models, GeminiProvider)}
    targets: list[Target] = []
    for name in s.llm_providers:
        key, models, cls = known[name]
        if key and models:
            provider = cls(key)
            targets += [Target(provider, m) for m in models]
    return ProviderChain(targets, s.llm_timeout_s) if targets else None
