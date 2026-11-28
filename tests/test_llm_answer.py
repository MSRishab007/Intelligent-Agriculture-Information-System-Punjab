"""Generation step of the chat (RAG): the model-written answer streams after the quoted one."""
import json

from fastapi.testclient import TestClient

from server import app as app_module
from server import llm


def events(client, query):
    with client.stream("POST", "/api/query", json={"query": query}) as response:
        lines = list(response.iter_lines())
    out = []
    for i, line in enumerate(lines):
        if line.startswith("event:"):
            out.append((line[6:].strip(), json.loads(lines[i + 1][5:])))
    return out


def test_prompt_numbers_sources_and_keeps_question():
    messages = llm.build_messages("Seed rate of wheat?", [{"n": 1, "source": "PAU", "locator": "p=9", "text": "40 kg per acre"}])
    assert messages[0]["role"] == "system" and "[2]" in messages[0]["content"]
    assert "[1] PAU (p=9)\n40 kg per acre" in messages[1]["content"] and "Seed rate of wheat?" in messages[1]["content"]


def test_generated_answer_streams_after_quoted_answer(monkeypatch):
    monkeypatch.setenv("AGRI_RATE_LIMIT", "0")
    seen = {}

    def fake_stream(question, context, computed="", stop=None):
        seen["context"], seen["computed"] = context, computed
        yield from ["Sangrur ", "led [1]."]

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "backend", lambda: "openai")
    monkeypatch.setattr(llm, "model_name", lambda: "test-model")
    monkeypatch.setattr(llm, "stream", fake_stream)
    stream = events(TestClient(app_module.app), "Which district had the highest wheat yield in 2019?")
    kinds = [k for k, _ in stream]
    assert kinds.index("llm_start") > max(i for i, k in enumerate(kinds) if k == "token")
    assert "".join(d["text"] for k, d in stream if k == "llm_token") == "Sangrur led [1]."
    assert kinds[-2:] == ["llm_done", "done"] and stream[-1][1]["llm"] == "test-model"
    assert "Sangrur" in seen["context"][0]["text"] and "5,766" in seen["computed"]


def test_model_failure_keeps_quoted_answer(monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("no model")
        yield  # pragma: no cover

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "stream", broken)
    stream = events(TestClient(app_module.app), "Tomato mandi price in Ludhiana")
    kinds = [k for k, _ in stream]
    assert "token" in kinds and "llm_error" in kinds and kinds[-1] == "done"


def test_generation_off(monkeypatch):
    monkeypatch.setenv("AGRI_LLM", "off")
    kinds = [k for k, _ in events(TestClient(app_module.app), "Tomato mandi price in Ludhiana")]
    assert "llm_start" not in kinds and kinds[-1] == "done"
