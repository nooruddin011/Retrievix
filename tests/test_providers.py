"""Hosted-model chain: order, quota handling and offline fallback. No network: HTTP is stubbed at the transport."""
import json

import httpx
import pytest

from ahsr.agent.graph import build_agent
from ahsr.agent.llm import HostedLLM, OfflineLLM, build_llm
from ahsr.agent.providers import (AllTargetsFailed, GeminiProvider, GroqProvider, ProviderChain, ProviderError,
                                  Target, _seconds, build_chain)
from ahsr.config import ConfigError, Settings
from ahsr.types import Hit

KEY = "gsk_super_secret"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Scripted:
    """A provider that replays replies; an exception instance is raised instead of returned."""

    def __init__(self, name, *replies):
        self.name, self.replies, self.calls = name, list(replies), []

    def complete(self, model, system, prompt, max_tokens, timeout, json_mode=False):
        self.calls.append((model, prompt, timeout))
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r


def groq(handler):
    return GroqProvider(KEY, transport=httpx.MockTransport(handler))


def ok(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def test_groq_request_shape_and_reply():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content), auth=req.headers["authorization"], url=str(req.url))
        return ok("  hello ")
    assert groq(handler).complete("openai/gpt-oss-20b", "sys", "hi", 50, 5) == "hello"
    assert seen["auth"] == f"Bearer {KEY}" and seen["url"].startswith("https://api.groq.com/")
    assert seen["max_completion_tokens"] == 50 and seen["reasoning_effort"] == "low"
    groq(handler)                                              # other models don't get gpt-oss options
    seen.clear()
    groq(handler).complete("some/other-model", "sys", "hi", 50, 5)
    assert "reasoning_effort" not in seen


@pytest.mark.parametrize("status,kind", [(401, "auth"), (403, "auth"), (404, "model"), (400, "rejected"), (413, "rejected"),
                                         (429, "rate_limit"), (500, "unavailable"), (503, "unavailable")])
def test_groq_errors_are_classified_and_never_leak_the_key(status, kind):
    p = groq(lambda r: httpx.Response(status, text=f"bad key {KEY}", headers={"retry-after": "7"}))
    with pytest.raises(ProviderError) as e:
        p.complete("m", "s", "p", 10, 5)
    assert e.value.kind == kind and e.value.retry_after == 7 and KEY not in repr(e.value)


def test_groq_timeouts_network_errors_and_malformed_bodies():
    def boom(exc):
        def handler(req):
            raise exc
        return handler
    for handler, kind in [(boom(httpx.ReadTimeout("x")), "timeout"), (boom(httpx.ConnectError("x")), "unavailable"),
                          (lambda r: httpx.Response(200, text="<html>"), "empty"),
                          (lambda r: httpx.Response(200, json={"choices": []}), "empty")]:
        with pytest.raises(ProviderError) as e:
            groq(handler).complete("m", "s", "p", 10, 5)
        assert e.value.kind == kind


def test_gemini_maps_sdk_errors_and_passes_a_timeout():
    class SdkError(Exception):
        def __init__(self, code, text=""):
            super().__init__(text)
            self.code = code

    class Models:
        error, seen = None, None

        def generate_content(self, **kw):
            Models.seen = kw
            if self.error:
                raise self.error
            return type("R", (), {"text": " hi "})()
    client = type("C", (), {"models": Models()})()
    p = GeminiProvider("k", client=client)
    assert p.complete("g", "s", "p", 10, 5, json_mode=True) == "hi"
    assert Models.seen["config"]["http_options"]["timeout"] == 5000
    assert Models.seen["config"]["response_mime_type"] == "application/json"
    for err, kind in [(SdkError(400, "API key not valid"), "auth"), (SdkError(429, "{'retryDelay': '31s'}"), "rate_limit"),
                      (SdkError(404), "model"), (SdkError(503), "unavailable"), (httpx.ReadTimeout("x"), "timeout"),
                      (OSError("down"), "unavailable")]:
        Models.error = err
        with pytest.raises(ProviderError) as e:
            p.complete("g", "s", "p", 10, 5)
        assert e.value.kind == kind
        if kind == "rate_limit":
            assert e.value.retry_after == 31


def test_real_gemini_sdk_accepts_our_config(monkeypatch):
    """Guards the config keys against SDK changes, using the real client with a stubbed HTTP layer."""
    from google import genai
    from google.genai import types
    types.GenerateContentConfig(system_instruction="s", max_output_tokens=5, response_mime_type="application/json",
                                http_options={"timeout": 5000})
    assert genai.Client(api_key="not-a-real-key").models


def test_chain_moves_to_the_next_model_then_provider_and_recovers():
    clock = Clock()
    g = Scripted("groq", ProviderError("rate_limit", 30), ProviderError("rate_limit"), "groq is back")
    m = Scripted("gemini", "from gemini")
    chain = ProviderChain([Target(g, "a"), Target(g, "b"), Target(m, "c")], 30, clock)
    assert chain.complete("s", "p") == ("from gemini", "gemini")
    assert [c[0] for c in g.calls] == ["a", "b"]
    assert [t["available"] for t in chain.status()] == [False, False, True]
    assert chain.complete("s", "p")[1] == "gemini" and len(g.calls) == 2       # resting targets are not hammered
    clock.t += 31
    assert chain.complete("s", "p") == ("groq is back", "groq")
    assert chain.status()[0] == {"provider": "groq", "model": "a", "available": True, "last_error": ""}


def test_chain_shares_one_deadline_across_targets():
    clock = Clock()

    class Slow(Scripted):
        def complete(self, *a, **k):
            clock.t += 29.5
            return super().complete(*a, **k)
    slow, never = Slow("groq", ProviderError("timeout")), Scripted("gemini", "x")
    with pytest.raises(AllTargetsFailed):
        ProviderChain([Target(slow, "a"), Target(never, "b")], 30, clock).complete("s", "p")
    assert never.calls == []


def test_empty_reply_counts_as_a_failure():
    chain = ProviderChain([Target(Scripted("groq", ""), "a"), Target(Scripted("gemini", "text"), "b")])
    assert chain.complete("s", "p") == ("text", "gemini")


def test_retry_after_formats():
    assert _seconds("12") == 12 and _seconds("1.5") == 1.5 and _seconds("7m12s") == 432 and _seconds("2h") == 7200
    assert _seconds(None) is None and _seconds("Wed, 21 Oct 2026 07:28:00 GMT") is None and _seconds("") is None


def test_build_chain_follows_keys_and_order():
    base = dict(groq_models=["a", "b"], gemini_models=["g"])
    assert build_chain(Settings(groq_api_key="", gemini_api_key="", **base)) is None
    assert isinstance(build_llm(Settings(groq_api_key="", gemini_api_key="")), OfflineLLM)
    both = build_chain(Settings(groq_api_key="x", gemini_api_key="y", **base))
    assert [(t.name, t.model) for t in both.targets] == [("groq", "a"), ("groq", "b"), ("gemini", "g")]
    flipped = build_chain(Settings(groq_api_key="x", gemini_api_key="y", llm_providers=["gemini", "groq"], **base))
    assert flipped.targets[0].name == "gemini"
    assert build_llm(Settings(groq_api_key="", gemini_api_key="y")).mode == "gemini"


def test_unknown_provider_is_a_clear_config_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDERS", "groq,openai")
    with pytest.raises(ConfigError, match="LLM_PROVIDERS"):
        Settings()


def hosted(*replies, grading=False):
    p = Scripted("groq", *replies)
    return HostedLLM(ProviderChain([Target(p, "m")]), grading), p


def test_decompose_parses_validates_and_falls_back():
    q = "how do I rotate my API token and also stop billing"
    assert hosted('Sure: ["rotate token", "stop billing", "stop billing", " "]')[0].decompose(q, 4) == ["rotate token", "stop billing"]
    for bad in ("no json", "[broken", "[1, 2]", "[]", ProviderError("auth")):
        assert hosted(bad)[0].decompose(q, 4) == OfflineLLM().decompose(q, 4)
    llm, p = hosted("[]")
    assert llm.decompose("ERR_0x884A", 4) == ["ERR_0x884A"] and p.calls == []


def test_grading_and_rewriting_stay_local_unless_enabled():
    hits = [Hit(id="1", score=1, text="cancel billing", payload={"source": "a.md"})]
    llm, p = hosted("[false]")
    assert llm.grade("stop billing", hits) == [True] and p.calls == []
    llm.rewrite("stop billing", [], hits)
    assert p.calls == []
    assert hosted("[false]", grading=True)[0].grade("stop billing", hits) == [False]
    assert hosted('["false"]', grading=True)[0].grade("stop billing", hits) == [True]     # strings aren't booleans
    assert hosted("[true, true]", grading=True)[0].grade("zzz", hits) == [False]          # wrong length
    assert hosted("new query\nextra", grading=True)[0].rewrite("q", [], hits) == "new query"


def test_a_question_costs_two_calls_and_reports_who_answered(container):
    llm, p = hosted('["how to stop billing"]', "Choose Terminate [1].")
    out = build_agent(container.retriever, llm, [], container.settings).invoke({"question": "how do I stop billing now"})
    assert len(p.calls) == 2 and out["answer"] == "Choose Terminate [1]." and out["answered_by"] == "groq"


def test_exhausted_quota_still_answers_and_is_labelled_offline(make_service):
    svc = make_service()
    llm, _ = hosted(ProviderError("rate_limit", 3600))
    svc.c.llm = llm
    svc.c.agent = build_agent(svc.c.retriever, llm, [], svc.s)
    out = svc.ask("how do I stop billing for my account")
    assert out["llm_mode"] == "offline" and out["citations"] and "[1]" in out["answer"]
    final = next(e for e in svc.ask_events("how do I stop billing for my account") if e["event"] == "synthesize")
    assert final["data"]["llm_mode"] == "offline"
    h = svc.health()
    assert h["llm_mode"] == "groq" and h["llm_targets"][0]["available"] is False
