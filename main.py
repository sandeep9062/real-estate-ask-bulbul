import hmac
import logging
import os
import re
import uuid
from collections import OrderedDict

from dotenv import load_dotenv
load_dotenv()

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pymongo.errors import PyMongoError

from llm import OLLAMA_URL, CHAT_MODEL, EMBED_MODEL

import agent
import data

app = FastAPI(title="Ask Bulbul")
log = logging.getLogger("ask-bulbul")

# Redact anything that could leak secrets into logs: Mongo connection strings,
# embedded credentials, and the shared API key. The message text itself is safe.
_URI_RE = re.compile(r"(mongodb(?:\+srv)?://)[^@#?]+@([^/#?]+)([/#?].*)?", re.IGNORECASE)


def _safe(text: str) -> str:
    text = _URI_RE.sub(r"\1[REDACTED]@\2\3", text)
    key = os.getenv("BULBUL_API_KEY", "")
    if key and key in text:
        text = text.replace(key, "[REDACTED]")
    return text
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:8000").split(","),
                   allow_methods=["POST", "GET"],
                   allow_headers=["Content-Type", "X-Bulbul-Key", "X-User-Id"])

DEV_MODE = os.getenv("DEV_MODE", "false").lower() == "true"

sessions = OrderedDict()  # in memory; use Redis in production


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = None


@app.post("/chat")
def chat(body: ChatIn, x_bulbul_key: str = Header(""), x_user_id: str = Header("")):
    # Require the shared secret from our own server, unless running in dev mode.
    secret = os.getenv("BULBUL_API_KEY", "")
    key_ok = bool(secret) and hmac.compare_digest(x_bulbul_key.encode(), secret.encode())
    if not DEV_MODE and not key_ok:
        raise HTTPException(401, "Missing or invalid X-Bulbul-Key")
    # Trust a user id only when your own server sends the shared secret.
    user_id = x_user_id if key_ok else None
    sid = body.session_id if body.session_id in sessions else str(uuid.uuid4())
    history = sessions.pop(sid, [])
    sessions[sid] = history
    while len(sessions) > 500:
        sessions.popitem(last=False)
    start = len(history)
    try:
        reply, cards = agent.answer(history, body.message, user_id)
    except (httpx.HTTPError, PyMongoError) as e:
        del history[start:]
        # Log the real cause (sanitized) so 503s are diagnosable; never secrets.
        log.error("chat failed: %s: %s", type(e).__name__, _safe(str(e)))
        raise HTTPException(503, "The assistant is unavailable. Please try again.")
    return {"session_id": sid, "reply": reply, "listings": cards}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/deep")
def health_deep(x_bulbul_key: str = Header("")):
    """Require the shared secret, then verify Ollama (models present) and MongoDB."""
    secret = os.getenv("BULBUL_API_KEY", "")
    key_ok = bool(secret) and hmac.compare_digest(x_bulbul_key.encode(), secret.encode())
    if not DEV_MODE and not key_ok:
        raise HTTPException(401, "Missing or invalid X-Bulbul-Key")
    results: dict[str, str] = {}
    # (a) Ollama reachable and both models present via /api/tags
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=10)
        r.raise_for_status()
        tags = [str(t.get("name", "")) for t in r.json().get("models", [])]
        missing = [m for m in (CHAT_MODEL, EMBED_MODEL)
                   if not any(t == m or t.startswith(m + ":") for t in tags)]
        results["ollama"] = "ok" if not missing else f"missing models: {', '.join(missing)}"
    except Exception as e:
        results["ollama"] = f"unreachable: {_safe(str(e))[:120]}"
    # (b) MongoDB ping
    try:
        data.db().client.admin.command("ping")
        results["mongo"] = "ok"
    except Exception as e:
        results["mongo"] = f"ping failed: {_safe(str(e))[:120]}"
    return results


@app.get("/")
def home():
    if not DEV_MODE:
        raise HTTPException(404, "Not found")
    return FileResponse(data.ROOT / "widget.html")
