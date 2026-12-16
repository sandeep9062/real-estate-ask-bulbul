import hmac
import os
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

import agent
import data

app = FastAPI(title="Ask Bulbul")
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
    except (httpx.HTTPError, PyMongoError):
        del history[start:]
        raise HTTPException(503, "The assistant is unavailable. Please try again.")
    return {"session_id": sid, "reply": reply, "listings": cards}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(data.ROOT / "widget.html")
