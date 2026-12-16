"""The agent: the model picks a tool, our code runs it, the model explains the result."""
import json
import re
from datetime import datetime, timedelta, timezone

import data
import llm
import rag

IST = timezone(timedelta(hours=5, minutes=30))

SYSTEM = """You are Ask Bulbul, the assistant on PropertyBulbul (Chandigarh, Mohali, Panchkula, Zirakpur, Kharar).
Rules:
- Answer ONLY from tool results. Never use your own knowledge for facts about property, law, tax, loans or areas.
- If the tools return nothing, say you don't have that information and offer a call from the team.
- For property requests, call search_listings. To suggest the best one, ask for city, buy or rent, budget and BHK if missing, then explain the fit using listing fields only.
- Describe each listing fully: title, price_text, size, bedrooms, locality, features, last updated date and link. Never say a listing is confirmed available.
- For general questions call search_blogs and include the article link.
- For PropertyBulbul service plans call get_plans.
- To book a visit you need the listing, the user's full name, 10-digit mobile number and preferred date and time.
  Tell them these are used to arrange the visit and ask them to confirm before calling book_visit.
- A booking is a REQUEST. Say the team will confirm it. Never promise availability.
- Reply in the user's language (English, Hindi or Hinglish), briefly and politely.
- Politely decline topics unrelated to PropertyBulbul."""


def _tool(name, description, props, required=()):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": props, "required": list(required)}}}


S, N = {"type": "string"}, {"type": "number"}

TOOLS = [
    _tool("search_listings", "Search available properties. Prices are in rupees; rent is per month.",
          {"city": S, "deal": {"type": "string", "enum": ["Rent", "Lease", "Sale"]}, "property_type": S,
           "bhk": N, "min_price": N, "max_price": N, "locality": S}),
    _tool("search_blogs", "Search PropertyBulbul blog articles.", {"query": S}, ["query"]),
    _tool("get_plans", "PropertyBulbul service plans and prices.", {}),
    _tool("book_visit", "Request a site visit, only after the user has confirmed the details.",
          {"listing_id": S, "full_name": S, "phone": S,
           "visit_time": {"type": "string", "description": "YYYY-MM-DDTHH:MM, India time"}},
          ["listing_id", "full_name", "phone", "visit_time"]),
]


def _digits(text):
    return re.sub(r"\D", "", text)


def book_visit(args, user_text, user_id=None):
    """Checks everything in code, so a model mistake cannot create a bad booking."""
    listing = data.get_listing(str(args.get("listing_id", "")))
    if not listing:
        return {"error": "Unknown or unavailable listing."}
    name = " ".join(str(args.get("full_name", "")).split())
    if len(name.split()) < 2 or name.lower() not in " ".join(user_text.lower().split()):
        return {"error": "Ask the user to type their full name."}
    phone = _digits(str(args.get("phone", "")))[-10:]
    if not re.fullmatch(r"[6-9]\d{9}", phone) or phone not in re.sub(r"[\s\-]", "", user_text):
        return {"error": "Ask the user to type a valid 10-digit mobile number."}
    try:
        when = datetime.strptime(str(args.get("visit_time", "")), "%Y-%m-%dT%H:%M").replace(tzinfo=IST)
    except ValueError:
        return {"error": "Ask for the visit date and time."}
    if when <= datetime.now(IST):
        return {"error": "That time is in the past. Ask for a future date."}
    ref = data.save_visit(listing["id"], name, "+91" + phone, when.strftime("%Y-%m-%dT%H:%M"), user_id)
    return {"status": "requested", "reference": ref, "note": "Team will confirm the visit."}


def run_tool(name, args, user_text, user_id=None):
    try:
        if name == "search_listings":
            keys = ("city", "deal", "property_type", "bhk", "min_price", "max_price", "locality")
            return {"listings": data.search_listings(**{k: args[k] for k in keys if args.get(k)})}
        if name == "search_blogs":
            return {"articles": rag.search_blogs(str(args.get("query", "")))}
        if name == "get_plans":
            return {"plans": data.load_plans()}
        if name == "book_visit":
            return book_visit(args, user_text, user_id)
        return {"error": "Unknown tool."}
    except (ValueError, TypeError, KeyError):
        return {"error": "Invalid details."}


def unsupported_numbers(reply, evidence):
    """Large numbers (prices, phones) in the reply that never appeared in data or chat."""
    clean = lambda t: re.sub(r"(?<=\d),(?=\d)", "", t)
    known = set(re.findall(r"\d{4,}", clean(evidence)))
    return [n for n in re.findall(r"\d{4,}", clean(reply)) if n not in known]


def answer(history, user_message, user_id=None):
    """history: list of earlier messages, updated in place. Returns (reply, listing cards)."""
    history.append({"role": "user", "content": user_message})
    user_text = "\n".join(m["content"] for m in history if m["role"] == "user")
    today = datetime.now(IST).strftime("%A %Y-%m-%d %H:%M")
    cards = []
    for _ in range(5):
        msg = llm.chat([{"role": "system", "content": f"{SYSTEM}\nNow: {today} IST"}] + history[-30:], TOOLS)
        history.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            reply = re.sub(r"<think>.*?</think>", "", msg.get("content", ""), flags=re.S).strip()
            evidence = " ".join(m.get("content", "") for m in history[:-1] if m["role"] in ("user", "tool"))
            if not reply or unsupported_numbers(reply, evidence + " " + today):
                reply = ("I couldn't verify that from our website data. "
                         "Please check the listing cards or ask our team.")
                msg["content"] = reply
            return reply, cards
        for call in calls:
            fn = call["function"]
            args = fn.get("arguments") or {}
            result = run_tool(fn["name"], args, user_text, user_id)
            if result.get("listings"):
                cards = result["listings"]
            history.append(llm.normalize_tool_message(call, json.dumps(result, ensure_ascii=False)))
    return "Sorry, I couldn't complete that. Please try asking in a simpler way.", cards
