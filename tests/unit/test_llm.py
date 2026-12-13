import io
import json

from guardmind.agents import llm as llm_module


def test_ollama_llm_sends_prompt_and_reads_reply(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["body"] = json.loads(request.data)
        return io.BytesIO(json.dumps({"response": '{"answer": "outbreak"}'}).encode())

    monkeypatch.setattr(llm_module.urllib.request, "urlopen", fake_urlopen)
    reply = llm_module.ollama_llm("qwen2.5-7b")("hello")

    assert reply == '{"answer": "outbreak"}'
    assert sent["url"] == "http://localhost:11434/api/generate"
    assert sent["body"]["model"] == "qwen2.5-7b"
    assert sent["body"]["prompt"] == "hello"
    assert sent["body"]["format"] == "json"
    assert sent["body"]["options"]["temperature"] == 0
    assert sent["body"]["stream"] is False


import urllib.error  # noqa: E402


def test_groq_llm_sends_json_mode_and_reads_reply(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["auth"] = request.get_header("Authorization")
        sent["body"] = json.loads(request.data)
        reply = {"choices": [{"message": {"content": '{"answer": "outbreak"}'}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr(llm_module.urllib.request, "urlopen", fake_urlopen)
    reply = llm_module.groq_llm("openai/gpt-oss-120b")("hello")

    assert reply == '{"answer": "outbreak"}'
    assert sent["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert sent["auth"] == "Bearer gsk_test"
    assert sent["body"]["model"] == "openai/gpt-oss-120b"
    assert sent["body"]["response_format"] == {"type": "json_object"}
    assert sent["body"]["temperature"] == 0


def test_groq_llm_waits_and_retries_when_rate_limited(monkeypatch):
    calls, waits = [], []

    def fake_urlopen(request, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests",
                                         {"retry-after": "2"}, None)
        reply = {"choices": [{"message": {"content": "{}"}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr(llm_module.urllib.request, "urlopen", fake_urlopen)
    llm = llm_module.groq_llm(sleep=waits.append)
    assert llm("hi") == "{}"
    assert len(calls) == 3 and waits == [2.0, 2.0]


def test_groq_llm_needs_a_key(monkeypatch, tmp_path):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)                 # no .env here
    try:
        llm_module.groq_llm()
        assert False, "should have raised"
    except RuntimeError as e:
        assert "GROQ_API_KEY" in str(e)
