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
