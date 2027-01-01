"""Conversations, follow-ups, ratings, insights and the knowledge map."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from ahsr.agent.llm import OfflineLLM
from ahsr.errors import BadRequest, NotFound
from ahsr.knowledge_map import KnowledgeMap

ME, OTHER = "a" * 32, "b" * 32
Q = "how do I cancel my subscription"


@pytest.fixture
def svc(make_service):
    s = make_service()
    yield s
    s.close()


def chat(svc, question, cid="new", who=ME):
    ev = {e["event"]: e["data"] for e in svc.chat_events(question, who, cid)}
    return ev["start"]["conversation_id"], ev["synthesize"], ev["decompose"]["sub_queries"]


def test_exchange_is_saved_and_reopened(svc):
    cid, final, subs = chat(svc, Q)
    chat(svc, "ERR_0x884A", cid)
    saved = svc.conversation(ME, cid)
    assert saved["title"] == Q and [t["question"] for t in saved["turns"]] == [Q, "ERR_0x884A"]
    first = saved["turns"][0]
    assert first["id"] == final["turn_id"] and first["answer"] == final["answer"]
    assert first["citations"] == final["citations"] and first["sub_queries"] == subs
    assert svc.conversations(ME)["conversations"][0]["turns"] == 2


def test_follow_up_carries_the_topic_into_the_search(svc):
    cid, _, _ = chat(svc, "what does ERR_0x884A mean")
    _, final, subs = chat(svc, "how do I fix it?", cid)
    assert "ERR_0x884A" in subs[0]
    assert final["citations"][0]["source"] == "errors.md"


@pytest.mark.parametrize("question, leans", [
    ("what about refunds?", True), ("why?", True), ("can I undo that", True), ("refunds", True),
    ("how do I rotate API tokens", False), ("ERR_0x1F02", False), ("what does --dry-run do with it", False)])
def test_only_dependent_questions_get_the_topic(question, leans):
    out = OfflineLLM.with_topic(question, "how do I cancel my subscription")
    assert ("subscription" in out) is leans
    if not leans:
        assert out == question


def test_a_new_subject_is_not_buried_by_an_old_error_code(svc):
    cid, _, _ = chat(svc, "webhook fails with ERR_0x884A and also how do I cancel my subscription")
    _, final, subs = chat(svc, "what about invoices?", cid)
    assert "invoices" in subs[0] and "subscription" in subs[0] and "ERR_0x884A" not in subs[0]
    assert final["citations"][0]["source"] == "billing.md"


def test_hosted_model_is_given_the_topic():
    from ahsr.agent.llm import HostedLLM
    from types import SimpleNamespace
    asked = []
    chain = SimpleNamespace(targets=[SimpleNamespace(name="groq")],
                            complete=lambda system, prompt, *a, **k: asked.append(prompt) or ('["refunds after cancelling"]', "groq"))
    llm = HostedLLM(chain)
    assert llm.decompose("and refunds?", 4, "cancel subscription") == ["refunds after cancelling"]
    assert "Previous topic: cancel subscription" in asked[0]
    llm.decompose("ERR_0x884A", 4, "cancel subscription")
    assert len(asked) == 1                               # a bare code still costs no call


def test_people_cannot_reach_each_others_chats(svc):
    cid, final, _ = chat(svc, Q)
    assert svc.conversations(OTHER)["conversations"] == []
    for attempt in (lambda: svc.conversation(OTHER, cid), lambda: svc.delete_conversations(OTHER, cid),
                    lambda: svc.rename_conversation(OTHER, cid, "x"), lambda: svc.rate(OTHER, final["turn_id"], 1),
                    lambda: svc.chat_events("more", OTHER, cid)):
        with pytest.raises(NotFound):
            attempt()
    svc.delete_conversations(OTHER)
    assert svc.insights(OTHER, 30)["questions"] == 0 and len(svc.conversations(ME)["conversations"]) == 1


@pytest.mark.parametrize("bad", [None, "", "short", "has spaces in this one"])
def test_client_id_is_validated(svc, bad):
    with pytest.raises(BadRequest):
        svc.conversations(bad)


def test_rename_and_delete(svc):
    cid, _, _ = chat(svc, Q)
    assert svc.rename_conversation(ME, cid, "  Billing  help ")["title"] == "Billing help"
    svc.delete_conversations(ME, cid)
    assert svc.conversations(ME)["conversations"] == [] and svc.insights(ME, 30)["questions"] == 0


def test_oldest_conversations_are_dropped(make_service):
    s = make_service(max_conversations=2)
    for q in ("ERR_0x884A", "ERR_0x1F02", "token scopes"):
        chat(s, q)
    assert [c["title"] for c in s.conversations(ME)["conversations"]] == ["token scopes", "ERR_0x1F02"]
    s.close()


def test_insights_count_answers_gaps_and_ratings(svc):
    _, good, _ = chat(svc, Q)
    _, bad, _ = chat(svc, "token scopes")
    chat(svc, "zebra migration patterns in kenya")
    svc.rate(ME, good["turn_id"], 1)
    svc.rate(ME, bad["turn_id"], -1)
    i = svc.insights(ME, 30)
    assert (i["questions"], i["answered"], i["helpful"], i["unhelpful"]) == (3, 2, 1, 1)
    assert {(g["question"], g["reason"]) for g in i["gaps"]} == {
        ("token scopes", "unhelpful"), ("zebra migration patterns in kenya", "not_found")}
    assert len(i["asked_at"]) == 3 and i["writers"] == {"offline": 3}
    assert "billing.md" in {s["source"] for s in i["sources"]}


def test_history_can_be_turned_off(make_service):
    s = make_service(history_path="")
    with pytest.raises(NotFound):
        s.conversations(ME)
    assert s.health()["history"] is False and s.ask(Q)["answer"]
    s.close()


def test_history_survives_a_restart(make_service, tmp_path):
    path = str(tmp_path / "deep" / "history.db")
    s = make_service(history_path=path)
    cid, _, _ = chat(s, Q)
    s.close()
    s = make_service(history_path=path)
    assert s.conversation(ME, cid)["turns"][0]["question"] == Q
    s.close()


def test_map_places_every_passage_and_locates_a_question(svc):
    m = svc.knowledge_map()
    assert m["shown"] == m["total"] == len(m["points"]) == svc.c.store.count()
    assert all(-1 <= p[a] <= 1 for p in m["points"] for a in "xy")
    assert all(a < b < len(m["points"]) for a, b, _ in m["links"])
    spot = svc.locate(Q)
    assert -1.1 <= spot["x"] <= 1.1 and spot["hits"][0]["id"] in {p["id"] for p in m["points"]}
    svc.put_document("new.md", "# New\n\nSomething else.")
    assert svc.knowledge_map()["total"] == m["total"] + 1


@pytest.mark.parametrize("n", [0, 1, 2, 3])
def test_tiny_maps_work(n):
    m = KnowledgeMap([{"id": str(i)} for i in range(n)], np.eye(max(n, 1), 8)[:n], n)
    assert len(m.as_dict()["points"]) == n
    assert len(m.locate(np.ones(8))) == 2


def test_http_contract():
    from ahsr.api.main import app
    h = {"X-Client-Id": "c" * 32}
    with TestClient(app) as c:
        assert c.get("/conversations").status_code == 400
        body = {"question": Q, "conversation_id": "new"}
        assert c.post("/ask/stream", json=body).status_code == 400        # before streaming starts
        assert c.post("/ask/stream", json={**body, "conversation_id": "nope"}, headers=h).status_code == 404
        assert "turn_id" in c.post("/ask/stream", json=body, headers=h).text
        assert "turn_id" not in c.post("/ask/stream", json={"question": Q}).text
        chat = c.get("/conversations", headers=h).json()["conversations"][0]
        turn = c.get(f"/conversations/{chat['id']}", headers=h).json()["turns"][0]
        assert c.post(f"/turns/{turn['id']}/rating", json={"rating": 1}, headers=h).status_code == 200
        assert c.post(f"/turns/{turn['id']}/rating", json={"rating": 5}, headers=h).status_code == 422
        assert c.get("/insights?days=7", headers=h).json()["helpful"] == 1
        assert c.get("/map").json()["points"] and c.post("/map/locate", json={"query": Q}).json()["hits"]
        assert c.patch(f"/conversations/{chat['id']}", json={"title": "T"}, headers=h).json()["title"] == "T"
        assert c.delete("/conversations", headers=h).json() == {"deleted": 1}
