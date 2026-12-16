"""Talks to the LLM: Ollama (default) or any OpenAI-compatible API.

Set LLM_PROVIDER=ollama (default) or LLM_PROVIDER=openai.
For openai, also set LLM_BASE_URL, LLM_API_KEY, CHAT_MODEL, EMBED_MODEL.
"""
import json
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()

# Ollama
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

# OpenAI-compatible hosted API
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")

# Models
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen3:8b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")


def _openai_headers():
    headers = {"Content-Type": "application/json"}
    if LLM_API_KEY:
        headers["Authorization"] = f"Bearer {LLM_API_KEY}"
    return headers


def chat(messages, tools):
    """Return a normalized message dict: {role, content, tool_calls: [...]}.
    tool_calls entries: {id, type, function: {name, arguments}} with arguments
    already parsed into a dict (works for both Ollama and OpenAI).
    """
    if LLM_PROVIDER == "openai":
        return _openai_chat(messages, tools)
    return _ollama_chat(messages, tools)


def _ollama_chat(messages, tools):
    r = httpx.post(
        f"{OLLAMA_URL}/api/chat",
        timeout=180,
        json={
            "model": CHAT_MODEL,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "think": False,
            "options": {"temperature": 0.1, "num_ctx": 8192},
        },
    )
    r.raise_for_status()
    msg = r.json()["message"]
    tool_calls = msg.get("tool_calls") or []
    if tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.get("id"),
                "type": "function",
                "function": {
                    "name": tc["function"]["name"],
                    "arguments": tc["function"].get("arguments") or {},
                },
            }
            for tc in tool_calls
        ]
    else:
        msg["tool_calls"] = None
    return msg


def _openai_chat(messages, tools):
    payload = {
        "model": CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "temperature": 0.1,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "required"
    r = httpx.post(
        f"{LLM_BASE_URL}/chat/completions",
        timeout=180,
        headers=_openai_headers(),
        json=payload,
    )
    r.raise_for_status()
    choice = r.json()["choices"][0]
    msg = choice.get("message", {})
    # OpenAI returns tool arguments as a JSON string; parse to dict.
    tool_calls = msg.get("tool_calls") or []
    normalized = []
    for tc in tool_calls:
        fn = tc.get("function", {})
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        normalized.append(
            {
                "id": tc.get("id"),
                "type": "function",
                "function": {"name": fn.get("name"), "arguments": args or {}},
            }
        )
    return {
        "role": msg.get("role", "assistant"),
        "content": msg.get("content", "") or "",
        "tool_calls": normalized or None,
    }


def normalize_tool_message(call, result_content):
    """Build a tool-result message carrying both Ollama (tool_name) and
    OpenAI (tool_call_id) fields. The caller sends the whole dict; each
    provider reads the field it understands.
    """
    return {
        "role": "tool",
        "tool_call_id": call.get("id"),
        "tool_name": call["function"]["name"],
        "content": result_content,
    }


def embed(texts):
    """Return a list of embedding vectors (one per input text)."""
    if LLM_PROVIDER == "openai":
        return _openai_embed(texts)
    return _ollama_embed(texts)


def _ollama_embed(texts):
    r = httpx.post(
        f"{OLLAMA_URL}/api/embed",
        timeout=180,
        json={"model": EMBED_MODEL, "input": texts},
    )
    r.raise_for_status()
    return r.json()["embeddings"]


def _openai_embed(texts):
    r = httpx.post(
        f"{LLM_BASE_URL}/embeddings",
        timeout=180,
        headers=_openai_headers(),
        json={"model": EMBED_MODEL, "input": texts},
    )
    r.raise_for_status()
    data = r.json()
    return [item["embedding"] for item in data["data"]]
