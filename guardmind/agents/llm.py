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


# ---------- cloud tier: Groq (OpenAI-compatible API) ----------
import os            # noqa: E402
import time          # noqa: E402
import urllib.error  # noqa: E402

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def load_env(path=".env") -> None:
    """Read KEY=VALUE lines from a local .env file into the environment (the file is never committed)."""
    if os.path.exists(path):
        for line in open(path, encoding="utf-8").read().replace("\r", "").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def groq_llm(model: str = "openai/gpt-oss-120b", timeout: int = 120, max_retries: int = 8,
             sleep=time.sleep):
    """Cloud LLM on Groq. Only aggregate numbers are ever sent; private cases never reach this tier.
    Waits and retries when Groq says 'too many requests' (free-tier rate limits)."""
    load_env()
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set (put it in the .env file)")

    def llm(prompt: str) -> str:
        body = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "low",
        }).encode()
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                   "User-Agent": "guardmind/0.1"}
        for attempt in range(max_retries):
            request = urllib.request.Request(GROQ_URL, data=body, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return json.loads(response.read())["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < max_retries - 1:
                    wait = float(e.headers.get("retry-after", 10) or 10)
                    sleep(min(wait, 60))
                    continue
                raise
        raise RuntimeError("Groq: too many retries")
    return llm
