"""Вызов модели через любой OpenAI-совместимый API."""
import os

import httpx2
from openai import OpenAI

BASE_URL = os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1")
API_KEY = os.environ.get("LLM_API_KEY", "ollama")
MODEL = os.environ.get("LLM_MODEL", "qwen3.6:27b")
SOCKET = os.environ.get("LLM_SOCKET")  # задан только в песочнице


def connect(base_url=BASE_URL, timeout=300):
    http = httpx2.Client(transport=httpx2.HTTPTransport(uds=SOCKET), timeout=timeout) if SOCKET else None
    return OpenAI(base_url=base_url, api_key=API_KEY, timeout=timeout, http_client=http)


client = connect()


def chat(messages, tools=None, thinking=False, **params):
    """Один запрос к модели. thinking включает рассуждения."""
    if tools:
        params["tools"] = tools
    if not thinking:
        params["reasoning_effort"] = "none"
    return client.chat.completions.create(model=MODEL, messages=messages, **params)
