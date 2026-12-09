"""Connection to a local LLM through Ollama (no cloud, no API key).

ollama_llm(model) returns a function llm(prompt) -> text, which is what the
agents expect. Uses only Python's standard library.
"""
import json
import urllib.request

OLLAMA_URL = "http://localhost:11434/api/generate"


def ollama_llm(model: str = "qwen2.5-7b", timeout: int = 120):
    def llm(prompt: str) -> str:
        body = json.dumps({
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",                 # Ollama forces valid JSON output
            "options": {"temperature": 0},    # same input -> same answer
        }).encode()
        request = urllib.request.Request(
            OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read())["response"]
    return llm
