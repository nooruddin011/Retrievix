"""Saved answers, metrics and cache headers."""
import pytest
from fastapi.testclient import TestClient

from ahsr.answer_cache import AnswerCache
from ahsr.metrics import Metrics

Q = "how do I cancel my subscription"


class Writer:
    """Stands in for a hosted model and counts how often it is asked to write."""
    mode = "groq"

    def __init__(self, real):
        self.real, self.calls, self.during, self.writer = real, 0, None, "groq"

    def __getattr__(self, name):
        return getattr(self.real, name)

    def answer(self, *a, **kw):
        self.calls += 1
        if self.during:
            self.during()
        return f"answer {self.calls} [1]", self.writer


@pytest.fixture
def svc(make_service):
    from ahsr.agent.graph import build_agent
    s = make_service()
    s.writer = Writer(s.c.llm)
    s.c.agent = build_agent(s.c.retriever, s.writer, [], s.s)
    yield s
    s.close()


def final(svc, **kw):
    events = list(svc.ask_events(Q, **kw))
    return [e["event"] for e in events], next(e["data"] for e in events if e["event"] == "synthesize")


def test_repeat_question_uses_the_saved_answer(svc):
    first, again = svc.ask(Q), svc.ask(f"  {Q.replace(' ', '  ')} ")
    assert (first["cached"], again["cached"], svc.writer.calls) == (False, True, 1)
    assert again["answer"] == first["answer"] and again["citations"] == first["citations"]


def test_stream_replays_the_same_steps(svc):
    live, a = final(svc)
    saved, b = final(svc)
    assert live == saved and svc.writer.calls == 1
    assert (a["cached"], b["cached"]) == (False, True)
    assert {**a, "cached": 0, "took_ms": 0} == {**b, "cached": 0, "took_ms": 0}
    assert svc.ask(Q)["sub_queries"]                     # an answer saved by the stream also serves /ask


def test_fresh_writes_a_new_answer_and_saves_it(svc):
    svc.ask(Q)
    assert svc.ask(Q, fresh=True)["answer"].startswith("answer 2")
    assert svc.ask(Q)["answer"].startswith("answer 2")


@pytest.mark.parametrize("change", [lambda s: s.put_document("new.md", "# New\n\nText."),
                                    lambda s: s.delete_document("cli.md"), lambda s: s.reindex()])
def test_document_changes_forget_saved_answers(svc, change):
    svc.ask(Q)
    change(svc)
    assert svc.ask(Q)["cached"] is False


def test_answer_written_during_a_change_is_not_saved(svc):
    svc.writer.during = lambda: svc.put_document("new.md", "# New\n\nText.")
    svc.ask(Q)
    svc.writer.during = None
    assert svc.ask(Q)["cached"] is False


def test_quoted_answers_are_not_saved(svc):
    svc.writer.writer = "offline"
    svc.ask(Q)
    assert svc.ask(Q)["cached"] is False


def test_cache_expires_evicts_and_can_be_disabled():
    now = [0.0]
    c = AnswerCache(2, 10, clock=lambda: now[0])
    for q in "abc":
        c.put(q, {"q": q}, 0)
    assert c.get("a") is None and c.get("c") == {"q": "c"}
    now[0] = 11
    assert c.get("c") is None
    off = AnswerCache(0, 10)
    off.put("a", {}, 0)
    assert off.get("a") is None


def test_histogram_buckets_are_cumulative():
    m = Metrics()
    for s in (0.01, 0.2, 99):
        m.observe("t", "help", s, path="/x")
    text = m.render()
    assert 't_bucket{path="/x",le="0.01"} 1' in text
    assert 't_bucket{path="/x",le="0.25"} 2' in text
    assert 't_bucket{path="/x",le="+Inf"} 3' in text and 't_count{path="/x"} 3' in text


@pytest.fixture(scope="module")
def client():
    from ahsr.api.main import app
    with TestClient(app) as c:
        yield c


def test_metrics_use_route_templates_not_raw_paths(client):
    client.get("/documents/billing.md")
    client.get("/some-secret-path-123")
    client.post("/ask", json={"question": Q})
    r = client.get("/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert 'path="/documents/{path:path}",status="200"' in r.text
    assert "billing.md" not in r.text and "some-secret" not in r.text
    assert 'ahsr_answers_total{writer="offline"}' in r.text
    assert "ahsr_vector_store_up 1" in r.text and "ahsr_indexed_passages" in r.text


def test_ui_files_are_revalidated_and_fonts_cached(client):
    assert client.get("/").headers["cache-control"] == "no-store"      # the page names the build, so it is never kept
    for path in ("/js/main.js", "/css/glass.css"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path
    assert "max-age" in client.get("/fonts/dmsans.woff").headers["cache-control"]
    assert client.get("/health").headers["cache-control"] == "no-store"
