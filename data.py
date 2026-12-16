"""All data access: reads the PropertyBulbul MongoDB."""
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from html import unescape
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

from bson import ObjectId
from pymongo import MongoClient

ROOT = Path(__file__).parent
SITE = os.getenv("SITE_URL", "https://www.propertybulbul.com")
PUBLIC_STATUS = ["Available", "Fresh", None]  # None = older documents without the field

# Only these fields ever reach the model. No contactNumber, adminNotes or user.
FIELDS = {k: 1 for k in (
    "title slug deal type propertyCategory price area facilities furnishing facing floor "
    "availability tenantPreference amenities location projectName builderName securityDeposit "
    "maintenanceCharge negotiable petsAllowed reraNumber postedBy updatedAt").split()}


@lru_cache(maxsize=1)
def db():
    return MongoClient(os.environ["MONGODB_URI"], serverSelectionTimeoutMS=5000).get_default_database()


def _live():
    return {"isActive": {"$ne": False}, "deletedAt": None, "listingAvailability": {"$in": PUBLIC_STATUS}}


def _like(text, exact=False):
    pattern = re.escape(str(text).strip())
    return {"$regex": f"^{pattern}$" if exact else pattern, "$options": "i"}


def inr(n):
    s = str(int(round(n)))
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return "₹" + (f"{head},{tail}" if head else tail)


def _public(p):
    area = p.get("area") or {}
    size = next((f"{a['value']:g} {a.get('unit', '')} ({label})" for label, a in (
        ("area", area), ("super built-up", area.get("superBuiltUpArea") or {}),
        ("carpet", area.get("carpetArea") or {})) if a.get("value")), None)
    loc, fac = p.get("location") or {}, p.get("facilities") or {}
    updated = p.get("updatedAt")
    out = {
        "id": str(p["_id"]), "title": p.get("title"), "deal": p.get("deal"),
        "type": p.get("propertyCategory") or p.get("type"),
        "price_text": inr(p["price"]) + (" per month" if p.get("deal") in ("Rent", "Lease") else ""),
        "city": loc.get("city"), "locality": loc.get("sector") or loc.get("address"),
        "landmark": loc.get("landmark"), "size": size,
        "bedrooms": fac.get("bedrooms"), "bathrooms": fac.get("bathrooms"), "parking": fac.get("parkings"),
        "last_updated": updated.strftime("%Y-%m-%d") if updated else None,
        "url": f"{SITE}/property/{p['slug']}" if p.get("slug") else f"{SITE}/properties",
    }
    for key in ("furnishing", "facing", "floor", "availability", "tenantPreference", "amenities",
                "projectName", "builderName", "negotiable", "petsAllowed", "reraNumber", "postedBy"):
        out[key] = p.get(key)
    for key in ("securityDeposit", "maintenanceCharge"):
        out[key] = inr(p[key]) if p.get(key) else None
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def search_listings(city=None, deal=None, property_type=None, bhk=None,
                    min_price=None, max_price=None, locality=None, limit=5):
    q, both = _live(), []
    if city:
        q["location.city"] = _like(city, exact=True)
    if deal:
        q["deal"] = _like(deal, exact=True)
    if property_type:
        both.append({"$or": [{"propertyCategory": _like(property_type)}, {"type": _like(property_type)}]})
    if locality:
        both.append({"$or": [{f: _like(locality)} for f in (
            "location.sector", "location.address", "location.landmark", "title", "projectName")]})
    if bhk:
        q["facilities.bedrooms"] = int(bhk)
    price = {op: float(v) for op, v in (("$gte", min_price), ("$lte", max_price)) if v}
    if price:
        q["price"] = price
    if both:
        q["$and"] = both
    rows = db().properties.find(q, FIELDS).sort("updatedAt", -1).limit(int(limit))
    return [_public(p) for p in rows]


def get_listing(listing_id):
    if not ObjectId.is_valid(listing_id):
        return None
    p = db().properties.find_one({**_live(), "_id": ObjectId(listing_id)}, FIELDS)
    return _public(p) if p else None


def _plain(html):
    text = re.sub(r"</(p|h\d|li|div|tr)>|<br\s*/?>", "\n\n", html or "", flags=re.I)
    return unescape(re.sub(r"<[^>]+>", " ", text)).strip()


def load_articles():
    q = {"status": {"$in": ["published", None]}, "isActive": {"$ne": False}, "deletedAt": None}
    rows = db().journals.find(q, {"title": 1, "slug": 1, "content": 1})
    return [{"title": j["title"], "url": f"{SITE}/journal/{j['slug']}", "body": _plain(j.get("content"))}
            for j in rows if j.get("content")]


def load_plans():
    return json.loads((ROOT / "content" / "plans.json").read_text(encoding="utf-8"))


def save_visit(listing_id, full_name, phone, visit_time, user_id=None):
    """Logged-in users get a normal Booking; guests are stored as chat leads."""
    now = datetime.now(timezone.utc)
    if user_id and ObjectId.is_valid(user_id) and db().users.find_one({"_id": ObjectId(user_id)}, {"_id": 1}):
        key = {"user": ObjectId(user_id), "property": ObjectId(listing_id), "date": visit_time}
        coll = db().bookings
        extra = {"status": "Pending", "createdAt": now, "updatedAt": now}
    else:
        user_id = None
        key = {"property": ObjectId(listing_id), "phone": phone, "date": visit_time}
        coll = db().chatleads
        extra = {"name": full_name, "status": "Pending", "createdAt": now}
    coll.update_one(key, {"$setOnInsert": extra}, upsert=True)
    ref = coll.find_one(key, {"_id": 1})["_id"]
    if user_id:
        db().users.update_one({"_id": ObjectId(user_id)}, {"$addToSet": {"bookedVisits": ref}})
        # Keep the number the visitor typed, so the team can reach them.
        db().chatleads.update_one({"booking": ref}, {"$setOnInsert": {
            "name": full_name, "phone": phone, "createdAt": now}}, upsert=True)
    return str(ref)
