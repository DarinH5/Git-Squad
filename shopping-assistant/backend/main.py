"""
FastAPI + SQLite auth backend (JWT + bcrypt).

Install:  pip install fastapi uvicorn pyjwt bcrypt python-multipart requests python-dotenv google-genai
Run:      SECRET_KEY="long-random-string" uvicorn main:app --reload
Docs:     http://localhost:8000/docs  (you can test signup/login here)
"""
import os
import re
import secrets
import sqlite3
import datetime as dt
from typing import Optional

import json
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

try:
    from google import genai
    from google.genai import errors
except ImportError:
    genai = None
    errors = None

try:
    from .ai import interpret_intent
    from .advanced_intent import analyze_shopping_request, build_gemini_prompt, merge_llm_interpretation, explain_plan
    from .recommendations import rank_products_for_request, summarize_recommendations
except ImportError:
    from ai import interpret_intent
    from advanced_intent import analyze_shopping_request, build_gemini_prompt, merge_llm_interpretation, explain_plan
    from recommendations import rank_products_for_request, summarize_recommendations

try:
    from .ebay_service import EbayAPIError, ebay_is_configured, search_ebay_products
except ImportError:
    from ebay_service import EbayAPIError, ebay_is_configured, search_ebay_products


import bcrypt
import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field




SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-for-local-development-only")

ALGORITHM = "HS256"
TOKEN_MINUTES = 60
DB_PATH = os.getenv("DB_PATH") or str(Path(__file__).resolve().parent / "shop.db")

# Initialize Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY and genai else None

app = FastAPI(
    title="Shopwise AI API",
    description="Authenticated shopping search, profile personalization, and orchestrated shopping agents.",
    version="1.0.0",
)
allowed_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


# ---------- Database ----------
SAMPLE_PRODUCTS = [
    ("Waterproof Hiking Boots", "Insulated boots for cold, wet trails", "footwear", "TrailCo", 89.99, 4.5),
    ("Trail Running Shoes", "Lightweight shoes with grippy soles", "footwear", "SprintX", 74.50, 4.3),
    ("Leather Chelsea Boots", "Classic everyday boots", "footwear", "Urbana", 129.00, 4.1),
    ("Insulated Winter Jacket", "Warm waterproof jacket for snow", "jackets", "NorthPeak", 159.99, 4.7),
    ("Packable Rain Jacket", "Ultralight shell that fits in a pocket", "jackets", "TrailCo", 64.99, 4.4),
    ("Fleece Pullover", "Soft midlayer for hiking and camping", "jackets", "NorthPeak", 49.99, 4.2),
    ("40L Hiking Backpack", "Waterproof pack with hip belt", "backpacks", "TrailCo", 94.00, 4.6),
    ("Daily Commuter Backpack", "Laptop sleeve and water bottle pocket", "backpacks", "Urbana", 59.95, 4.0),
    ("Wireless Earbuds", "Noise cancelling with 24 hour case", "electronics", "SoundWave", 79.99, 4.3),
    ("Portable Phone Charger", "10000mAh power bank, USB-C", "electronics", "VoltGo", 24.99, 4.5),
    ("Insulated Water Bottle", "Keeps drinks cold 24 hours", "kitchen", "HydroMax", 29.95, 4.8),
    ("Pour Over Coffee Set", "Glass dripper with reusable filter", "kitchen", "BrewCraft", 39.00, 4.4),
]


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash BLOB NOT NULL,
                recovery_hash BLOB
            )"""
        )
        # Older databases were created without recovery_hash, so add it if it's missing
        user_columns = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        if "recovery_hash" not in user_columns:
            conn.execute("ALTER TABLE users ADD COLUMN recovery_hash BLOB")
        # Profile fields are added in-place so existing accounts/databases keep working.
        profile_columns = {
            "display_name": "TEXT NOT NULL DEFAULT ''",
            "budget_min": "REAL",
            "budget_max": "REAL",
            "preferred_categories": "TEXT NOT NULL DEFAULT '[]'",
            "preferred_brands": "TEXT NOT NULL DEFAULT '[]'",
            "avoided_brands": "TEXT NOT NULL DEFAULT '[]'",
            "interests": "TEXT NOT NULL DEFAULT ''",
            "preferred_retailers": "TEXT NOT NULL DEFAULT '[]'",
            "profile_notes": "TEXT NOT NULL DEFAULT ''",
            "theme": "TEXT NOT NULL DEFAULT 'Cream'",
        }
        for column, definition in profile_columns.items():
            if column not in user_columns:
                conn.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                category TEXT,
                brand TEXT,
                price REAL,
                rating REAL,
                image_url TEXT,
                product_url TEXT
            )"""
        )
        # eBay metadata is added in-place. Existing product IDs remain unchanged,
        # so project_items references continue to work.
        product_columns = {row[1] for row in conn.execute("PRAGMA table_info(products)")}
        if "source" not in product_columns:
            conn.execute("ALTER TABLE products ADD COLUMN source TEXT NOT NULL DEFAULT 'local'")
        if "external_id" not in product_columns:
            conn.execute("ALTER TABLE products ADD COLUMN external_id TEXT")
        if "retailer" not in product_columns:
            conn.execute("ALTER TABLE products ADD COLUMN retailer TEXT")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_products_source_external "
            "ON products(source, external_id)"
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                name TEXT NOT NULL
            )"""
        )
        # A product can be in a project only once (composite primary key)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS project_items (
                project_id INTEGER NOT NULL REFERENCES projects(id),
                product_id INTEGER NOT NULL REFERENCES products(id),
                added_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (project_id, product_id)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS saved_searches (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                query TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        # Seed sample data so the UI has something to show (replace with a real dataset later)
        if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            for i, (title, desc, cat, brand, price, rating) in enumerate(SAMPLE_PRODUCTS):
                conn.execute(
                    "INSERT INTO products (title, description, category, brand, price, rating, image_url) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (title, desc, cat, brand, price, rating,
                     f"https://picsum.photos/seed/shop{i}/400/300"),
                )


init_db()


def get_db():
    # check_same_thread=False because FastAPI may use different threads
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# ---------- Schemas ----------
class SignupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=8, max_length=72)  # bcrypt limit is 72 bytes


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class PasswordConfirm(BaseModel):
    password: str = Field(max_length=72)


class RecoverRequest(BaseModel):
    username: str = Field(max_length=32)
    recovery_code: str = Field(max_length=64)
    new_password: str = Field(min_length=8, max_length=72)




class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"

class AISearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=12, ge=1, le=50)


class SavedSearchCreate(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class ProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=80)
    budget_min: Optional[float] = Field(default=None, ge=0, le=1000000)
    budget_max: Optional[float] = Field(default=None, ge=0, le=1000000)
    preferred_categories: Optional[list[str]] = Field(default=None, max_length=20)
    preferred_brands: Optional[list[str]] = Field(default=None, max_length=30)
    avoided_brands: Optional[list[str]] = Field(default=None, max_length=30)
    interests: Optional[str] = Field(default=None, max_length=500)
    preferred_retailers: Optional[list[str]] = Field(default=None, max_length=30)
    profile_notes: Optional[str] = Field(default=None, max_length=500)
    theme: Optional[str] = Field(default=None, pattern="^(Cream|Light|Dark|UT Knoxville)$")


# ---------- Auth helpers ----------
def hash_password(password: str) -> bytes:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())


def verify_password(password: str, password_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash)
    except ValueError:  # e.g. a password longer than bcrypt's 72-byte limit
        return False


def ensure_bcrypt_safe(password: str):
    """bcrypt only handles 72 bytes; accented or emoji characters use more than one byte each."""
    if len(password.encode()) > 72:
        raise HTTPException(status_code=422, detail="Password is too long")


# ---------- Recovery codes ----------
# Each account gets a one-time recovery code when it is created. It's shown to the user once,
# and only a bcrypt hash of it is stored (just like a password). A production app would email
# a reset link instead, but this works without any email setup.
RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, which are easy to confuse


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(16))  # about 80 bits of randomness
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))  # e.g. K7QM-2XD9-HV4T-PB8R


def normalize_code(code: str) -> str:
    """Ignore case, dashes, and spaces so users can type the code any way they like."""
    return re.sub(r"[^A-Za-z0-9]", "", code).upper()


def hash_recovery_code(code: str) -> bytes:
    return bcrypt.hashpw(normalize_code(code).encode(), bcrypt.gensalt())


def verify_recovery_code(code: str, code_hash: bytes) -> bool:
    try:
        return bcrypt.checkpw(normalize_code(code).encode(), code_hash)
    except ValueError:
        return False


# Used so a wrong username takes as long to reject as a wrong code (hides which usernames exist)
DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt())


def create_token(username: str) -> str:
    expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": username, "exp": expires}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    token: str = Depends(oauth2_scheme), db: sqlite3.Connection = Depends(get_db)
):
    """Dependency: add `user = Depends(get_current_user)` to protect any route."""
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("sub")
    except jwt.PyJWTError:
        raise credentials_error
    row = db.execute("SELECT id, username FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        raise credentials_error
    return dict(row)


# ---------- Routes ----------
@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "shopwise-ai"}


@app.get("/me")
def me(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT id, username, display_name, budget_min, budget_max, preferred_categories, "
        "preferred_brands, avoided_brands, interests, preferred_retailers, profile_notes, theme "
        "FROM users WHERE id = ?", (user["id"],)
    ).fetchone()
    return serialize_profile(row)


def serialize_profile(row):
    data = dict(row)
    for key in ("preferred_categories", "preferred_brands", "avoided_brands", "preferred_retailers"):
        try:
            data[key] = json.loads(data.get(key) or "[]")
        except (TypeError, json.JSONDecodeError):
            data[key] = []
    return data


@app.get("/me/profile")
def get_profile(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT id, username, display_name, budget_min, budget_max, preferred_categories, "
        "preferred_brands, avoided_brands, interests, preferred_retailers, profile_notes, theme "
        "FROM users WHERE id = ?", (user["id"],)
    ).fetchone()
    return serialize_profile(row)


@app.patch("/me/profile")
def update_profile(
    body: ProfileUpdate,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    values = body.model_dump(exclude_unset=True)
    if "budget_min" in values and "budget_max" in values:
        if values["budget_min"] is not None and values["budget_max"] is not None and values["budget_min"] > values["budget_max"]:
            raise HTTPException(status_code=422, detail="Minimum budget cannot exceed maximum budget.")
    list_fields = {"preferred_categories", "preferred_brands", "avoided_brands", "preferred_retailers"}
    updates = {}
    for key, value in values.items():
        if key in list_fields:
            cleaned = []
            for item in value or []:
                item = str(item).strip()[:80]
                if item and item.lower() not in {x.lower() for x in cleaned}:
                    cleaned.append(item)
            updates[key] = json.dumps(cleaned)
        elif isinstance(value, str):
            updates[key] = value.strip()
        else:
            updates[key] = value
    if "budget_min" in updates and "budget_max" not in updates:
        current = db.execute("SELECT budget_max FROM users WHERE id = ?", (user["id"],)).fetchone()
        if updates["budget_min"] is not None and current["budget_max"] is not None and updates["budget_min"] > current["budget_max"]:
            raise HTTPException(status_code=422, detail="Minimum budget cannot exceed your saved maximum.")
    if "budget_max" in updates and "budget_min" not in updates:
        current = db.execute("SELECT budget_min FROM users WHERE id = ?", (user["id"],)).fetchone()
        if updates["budget_max"] is not None and current["budget_min"] is not None and updates["budget_max"] < current["budget_min"]:
            raise HTTPException(status_code=422, detail="Maximum budget cannot be below your saved minimum.")
    if updates:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        db.execute(f"UPDATE users SET {assignments} WHERE id = ?", (*updates.values(), user["id"]))
        db.commit()
    return get_profile(user, db)


def get_shopping_profile(db, user_id):
    row = db.execute(
        "SELECT budget_min, budget_max, preferred_categories, preferred_brands, avoided_brands, "
        "interests, preferred_retailers, profile_notes FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if not row:
        return {}
    data = dict(row)
    for key in ("preferred_categories", "preferred_brands", "avoided_brands", "preferred_retailers"):
        try:
            data[key] = json.loads(data.get(key) or "[]")
        except (TypeError, json.JSONDecodeError):
            data[key] = []
    return data


def personalize_products(products, profile):
    """Apply explainable profile signals without hiding otherwise relevant matches."""
    preferred_categories = {x.casefold() for x in profile.get("preferred_categories", [])}
    preferred_brands = {x.casefold() for x in profile.get("preferred_brands", [])}
    avoided_brands = {x.casefold() for x in profile.get("avoided_brands", [])}
    preferred_retailers = {x.casefold() for x in profile.get("preferred_retailers", [])}
    interest_terms = [x.casefold() for x in re.findall(r"[A-Za-z0-9]+", " ".join([
        profile.get("interests", ""), profile.get("profile_notes", "")
    ])) if len(x) > 3]
    low, high = profile.get("budget_min"), profile.get("budget_max")
    for product in products:
        score, reasons = 0, []
        category = str(product.get("category") or "").casefold()
        brand = str(product.get("brand") or "").casefold()
        retailer = str(product.get("retailer") or "").casefold()
        price = product.get("price")
        if category and category in preferred_categories:
            score += 12
            reasons.append("Matches a category in your profile")
        if brand and brand in preferred_brands:
            score += 15
            reasons.append("From one of your preferred brands")
        if brand and brand in avoided_brands:
            score -= 25
            reasons.append("Brand is on your avoid list")
        if retailer and any(retailer == x or retailer.endswith("." + x) for x in preferred_retailers):
            score += 8
            reasons.append("Matches a preferred retailer")
        if price is not None and high is not None:
            if price <= high:
                score += 8
                reasons.append("Within your saved budget")
            else:
                score -= 12
                reasons.append("Above your saved maximum budget")
        if price is not None and low is not None and price < low:
            score -= 2
        searchable = " ".join(str(product.get(k) or "") for k in ("title", "description", "category", "brand")).casefold()
        matched_interests = [term for term in set(interest_terms) if term in searchable]
        if matched_interests:
            score += min(8, len(matched_interests) * 2)
            reasons.append("Matches interests in your profile")
        product["personalization_score"] = score
        product["personalization_reasons"] = reasons
        rating = product.get("rating") or 0
        product["recommendation_score"] = max(
            0, min(100, int(rating * 10 + score))
        )
    products.sort(key=lambda x: (x.get("personalization_score", 0), x.get("rating") or 0), reverse=True)
    return products


@app.get("/me/preferences")
def get_preferences(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    return get_shopping_profile(db, user["id"])


@app.post("/signup", status_code=201)
def signup(body: SignupRequest, db: sqlite3.Connection = Depends(get_db)):
    """Create a password account and return its one-time recovery code."""
    ensure_bcrypt_safe(body.password)
    username = body.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=422, detail="Username must contain at least 3 non-space characters")
    if db.execute(
        "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)
    ).fetchone():
        raise HTTPException(status_code=409, detail="That username is taken")

    recovery_code = new_recovery_code()
    password_hash = hash_password(body.password)
    recovery_hash = hash_recovery_code(recovery_code)
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone():
            raise HTTPException(status_code=409, detail="That username is taken")
        db.execute(
            "INSERT INTO users (username, password_hash, recovery_hash) VALUES (?, ?, ?)",
            (username, password_hash, recovery_hash),
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="That username is taken") from exc

    return {"message": "Account created", "recovery_code": recovery_code}


# Change password while logged in. Needs the current password, so a stolen session can't lock you out.
# Returns 400 (not 401) for a wrong password, because the frontend treats 401 as "token expired".
@app.post("/me/password")
def change_password(
    body: PasswordChange,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    ensure_bcrypt_safe(body.new_password)
    row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
    if not verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (hash_password(body.new_password), user["id"]),
    )
    db.commit()
    return {"message": "Password changed"}


# Make a fresh recovery code (also how accounts created before this feature get their first one).
# The old code stops working.
@app.post("/me/recovery-code")
def regenerate_recovery_code(
    body: PasswordConfirm,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
    if not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="Password is incorrect")
    code = new_recovery_code()
    db.execute("UPDATE users SET recovery_hash = ? WHERE id = ?", (hash_recovery_code(code), user["id"]))
    db.commit()
    return {"recovery_code": code}


# Forgot-password reset: no login needed, the recovery code proves who you are.
# The code is single use. A new one is issued after every successful reset.
@app.post("/recover")
def recover_password(body: RecoverRequest, db: sqlite3.Connection = Depends(get_db)):
    ensure_bcrypt_safe(body.new_password)
    row = db.execute(
        "SELECT id, recovery_hash FROM users WHERE username = ?", (body.username,)
    ).fetchone()
    stored = row["recovery_hash"] if row and row["recovery_hash"] else DUMMY_HASH
    code_ok = verify_recovery_code(body.recovery_code, stored)
    # One generic message for unknown user, no code on file, and wrong code
    if row is None or not row["recovery_hash"] or not code_ok:
        raise HTTPException(status_code=400, detail="Invalid username or recovery code")
    new_code = new_recovery_code()
    db.execute(
        "UPDATE users SET password_hash = ?, recovery_hash = ? WHERE id = ?",
        (hash_password(body.new_password), hash_recovery_code(new_code), row["id"]),
    )
    db.commit()
    return {"message": "Password reset", "recovery_code": new_code}


# ---------- Search helpers ----------
# Words that carry no meaning for matching ("show me boots" -> "boots")
FILLER_WORDS = {
    "a", "an", "the", "i", "me", "my", "some", "any", "show", "find", "get", "want", "need",
    "looking", "look", "for", "please", "something", "anything", "item", "items", "product",
    "products", "price", "priced", "cost", "costs", "costing", "dollar", "dollars", "bucks",
}
_NUM = r"\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)(?![A-Za-z])"  # a number, optional $, but not "40L"


def _num(text):
    return float(text.replace(",", ""))


def parse_search(q: str):
    """Split a search like 'boots under $100' into (words, shown_words, min_price, max_price).
    words are used for matching (plurals trimmed); shown_words are as the user typed them.

    Understands: under/below/less than/up to/max, over/above/more than/at least/min,
    'between 50 and 80', '$50-$80', 'around $60', a bare '$60' or '60 dollars', and a query
    that is only a number. Numbers without a $ or keyword (like '40L backpack') stay as text.
    """
    text, lo, hi = q, None, None

    def take(pattern):
        """Find a pattern, remove it from text, and return the match (or None)."""
        nonlocal text
        m = re.search(pattern, text, re.I)
        if m:
            text = text[:m.start()] + " " + text[m.end():]
        return m

    m = take(rf"\bbetween\s+{_NUM}\s*(?:and|to|-)\s*{_NUM}") or take(
        r"\$\s*(\d+(?:\.\d+)?)\s*(?:-|to)\s*\$?\s*(\d+(?:\.\d+)?)"
    )
    if m:
        lo, hi = sorted((_num(m.group(1)), _num(m.group(2))))

    m = take(rf"(?:\b(?:under|below|less than|cheaper than|up to|within|at most|max(?:imum)?)|<=?)\s*{_NUM}")
    if m:
        hi = _num(m.group(1))
    m = take(rf"(?:\b(?:over|above|more than|at least|min(?:imum)?)|>=?)\s*{_NUM}")
    if m:
        lo = _num(m.group(1))

    if lo is None and hi is None:  # "around $60", "$60", "60 dollars", or just "60"
        m = (
            take(rf"(?:\b(?:around|about|near|roughly|approximately)|~)\s*{_NUM}")
            or take(r"\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)")
            or take(r"\b(\d+(?:\.\d+)?)\s*(?:dollars?|bucks)\b")
            or (re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", text) and take(r"(\d+(?:\.\d+)?)"))
        )
        if m:
            target = _num(m.group(1))
            lo, hi = round(target * 0.75, 2), round(target * 1.25, 2)

    words, shown = [], []
    for w in re.findall(r"[A-Za-z0-9']+", text):
        if w.lower() in FILLER_WORDS:
            continue
        shown.append(w)
        if len(w) > 3 and w.lower().endswith("s"):  # crude plural handling: boots -> boot
            w = w[:-1]
        words.append(w)
    return words, shown, lo, hi


def search_products(db, q="", min_price=None, max_price=None, category=None, limit=12):
    """The one place that searches the products table. Used by /search and by the AI agent."""
    words, shown, parsed_lo, parsed_hi = parse_search(q)
    # Explicit parameters (from the Browse page filters) win over prices typed in the text
    lo = min_price if min_price is not None else parsed_lo
    hi = max_price if max_price is not None else parsed_hi

    sql = "SELECT * FROM products WHERE 1=1"
    args = []
    # Every word must appear somewhere (title, description, category, brand)
    for word in words:
        like = f"%{word}%"
        sql += " AND (title LIKE ? OR description LIKE ? OR category LIKE ? OR brand LIKE ?)"
        args += [like, like, like, like]
    if lo is not None:
        sql += " AND price >= ?"
        args.append(lo)
    if hi is not None:
        sql += " AND price <= ?"
        args.append(hi)
    if category:
        sql += " AND category = ?"
        args.append(category)
    sql += " ORDER BY rating DESC LIMIT ?"
    args.append(min(limit, 50))
    rows = db.execute(sql, args).fetchall()
    return {
        "query": q,
        "applied": {"text": " ".join(shown), "min_price": lo, "max_price": hi},
        "results": [dict(r) for r in rows],
    }

def interpret_search_query(query, categories):
    """Use Gemini when configured; deterministic parsing is the reliable fallback."""
    local = interpret_intent(query, categories)
    if gemini_client is None:
        return local
    prompt = build_gemini_prompt(query, categories, local)
    try:
        response = gemini_client.models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        parsed = json.loads(response.text or "{}")
        result = merge_llm_interpretation(local, parsed, categories)
        result["explanation"] = result.get("explanation") or explain_plan(result)
        return result
    except Exception:
        # Provider outages, malformed JSON, and rate limits must not break shopping.
        return local



def save_ebay_products(db, products):
    """Upsert eBay or mock listings while retaining stable SQLite IDs."""
    saved_ids = []

    for product in products:
        external_id = product.get("external_id")
        if not external_id:
            continue

        source = product.get("source", "ebay")
        retailer = product.get("retailer", "eBay")

        db.execute(
            """INSERT INTO products
               (title, description, category, brand, price, rating, image_url,
                product_url, source, external_id, retailer)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, external_id) DO UPDATE SET
                 title=excluded.title,
                 description=excluded.description,
                 category=excluded.category,
                 brand=excluded.brand,
                 price=excluded.price,
                 rating=excluded.rating,
                 image_url=excluded.image_url,
                 product_url=excluded.product_url,
                 retailer=excluded.retailer""",
            (
                product.get("title") or "Untitled listing",
                product.get("description"),
                product.get("category"),
                product.get("brand"),
                product.get("price"),
                product.get("rating"),
                product.get("image_url"),
                product.get("product_url"),
                source,
                external_id,
                retailer,
            ),
        )

        row = db.execute(
            "SELECT id FROM products WHERE source = ? AND external_id = ?",
            (source, external_id),
        ).fetchone()

        if row:
            saved_ids.append(row["id"])

    db.commit()

    if not saved_ids:
        return []

    marks = ",".join("?" for _ in saved_ids)
    rows = db.execute(
        f"SELECT * FROM products WHERE id IN ({marks})",
        saved_ids,
    ).fetchall()

    by_id = {row["id"]: dict(row) for row in rows}
    return [by_id[pid] for pid in saved_ids if pid in by_id]




def retrieve_products(db, query="", min_price=None, max_price=None,
                      category=None, limit=12):
    """Retrieve products from eBay or mock mode, falling back to SQLite."""

    if ebay_is_configured():
        try:
            listings = search_ebay_products(
                query=query,
                min_price=min_price,
                max_price=max_price,
                limit=limit,
            )

            products = save_ebay_products(db, listings)

            if category:
                products = [
                    p for p in products
                    if (p.get("category") or "").casefold()
                    == category.casefold()
                ]

            source = (
                "mock"
                if listings and listings[0].get("source") == "mock"
                else "ebay"
            )

            return products[:limit], source

        except EbayAPIError as exc:
            print(f"eBay search unavailable; using local catalog: {exc}")

    local = search_products(
        db, query, min_price, max_price, category, limit
    )

    return local["results"], "local"



@app.get("/ebay/status", tags=["system"])
def ebay_status():
    """Credential-presence check; does not expose secrets or make an eBay request."""
    return {
        "configured": ebay_is_configured(),
        "environment": os.getenv("EBAY_ENV", "production").lower(),
        "message": "eBay credentials detected" if ebay_is_configured()
                   else "Add EBAY_CLIENT_ID and EBAY_CLIENT_SECRET to the backend .env file",
    }


@app.get("/search")
def search(
    q: str = Query(default="", max_length=500),
    min_price: Optional[float] = Query(default=None, ge=0),
    max_price: Optional[float] = Query(default=None, ge=0),
    category: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=12, ge=1, le=50),
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    profile = get_shopping_profile(db, user["id"])
    _, _, query_min, query_max = parse_search(q)
    effective_min = min_price if min_price is not None else (query_min if query_min is not None else profile.get("budget_min"))
    effective_max = max_price if max_price is not None else (query_max if query_max is not None else profile.get("budget_max"))
    products, source = retrieve_products(db, q, effective_min, effective_max, category, limit)
    return {
        "query": q,
        "applied": {"min_price": effective_min, "max_price": effective_max, "category": category},
        "source": source,
        "results": personalize_products(products, profile),
    }


@app.get("/categories")
def categories(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
    return [r["category"] for r in rows]

@app.post("/ai-search")
def ai_search(
    body: AISearchRequest,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    # Get categories from the database
    category_rows = db.execute(
        "SELECT DISTINCT category FROM products ORDER BY category"
    ).fetchall()

    categories = [
        row["category"]
        for row in category_rows
        if row["category"]
    ]

    # Ask Gemini to interpret the request
    filters = interpret_search_query(body.query, categories)

    keywords = filters.get("keywords", "")
    category = filters.get("category")
    min_price = filters.get("min_price")
    max_price = filters.get("max_price")

    # Validate Gemini's returned values
    if not isinstance(keywords, str):
        raise HTTPException(
            status_code=502,
            detail="Invalid keywords returned by Gemini."
        )

    if category not in categories:
        category = None

    try:
        min_price = float(min_price) if min_price is not None else None
        max_price = float(max_price) if max_price is not None else None
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="Invalid price filters returned by Gemini."
        )

    if (
        (min_price is not None and min_price < 0)
        or (max_price is not None and max_price < 0)
        or (
            min_price is not None
            and max_price is not None
            and min_price > max_price
        )
    ):
        raise HTTPException(
            status_code=502,
            detail="Gemini returned an invalid price range."
        )

    effective_limit = min(body.limit, max(1, int(filters.get("requested_count") or body.limit)))
    products, source = retrieve_products(
        db=db, query=keywords, min_price=min_price, max_price=max_price,
        category=category, limit=effective_limit
    )

    profile = get_shopping_profile(db, user["id"])
    ranked = personalize_products(products, profile)
    ranked = rank_products_for_request(ranked, filters, effective_limit)
    return {
        "query": body.query,
        "interpretation": filters.get("explanation", ""),
        "source": source,
        "applied": {
            "keywords": keywords,
            "min_price": min_price,
            "max_price": max_price,
            "category": category
        },
        "intent": filters,
        "recommendation_summary": summarize_recommendations(ranked),
        "agents": [
            {"name": "Shopping Intent Agent", "status": "complete", "task": "Extracted product keywords, constraints, priorities, and preferences."},
            {"name": "Profile Agent", "status": "complete", "task": "Applied saved shopping preferences."},
            {"name": "Recommendation Agent", "status": "complete", "task": "Ranked matching products and generated explanations."}
        ],
        "personalized": bool(any(profile.get(k) for k in ("preferred_categories", "preferred_brands", "avoided_brands", "budget_min", "budget_max", "preferred_retailers", "interests", "profile_notes"))),
        "results": ranked
    }


@app.post("/agents/shop")
def agent_shop(
    body: AISearchRequest,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    """Orchestrated shopping workflow: interpret -> retrieve -> personalize -> recommend."""
    category_rows = db.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
    categories = [r["category"] for r in category_rows if r["category"]]
    profile = get_shopping_profile(db, user["id"])
    filters = interpret_intent(body.query, categories)
    if gemini_client:
        try:
            filters = interpret_search_query(body.query, categories)
            keywords = filters.get("keywords") if isinstance(filters.get("keywords"), str) else body.query
            category = filters.get("category") if filters.get("category") in categories else None
            try:
                low = float(filters["min_price"]) if filters.get("min_price") is not None else None
                high = float(filters["max_price"]) if filters.get("max_price") is not None else None
            except (ValueError, TypeError):
                low, high = None, None
            explanation = filters.get("explanation") or "I interpreted your request and ranked products using your preferences."
        except HTTPException:
            words, shown, low, high = parse_search(body.query)
            keywords = " ".join(shown) or body.query
            category = None
            explanation = "Gemini was unavailable, so I used the built-in shopping intent parser and your saved preferences."
    else:
        keywords = filters.get("keywords") or body.query
        low, high = filters.get("min_price"), filters.get("max_price")
        category = filters.get("category") if filters.get("category") in categories else None
        explanation = filters.get("explanation") or "I used the built-in shopping intent parser and your saved preferences. Add a Gemini API key to enable LLM-assisted interpretation."
    if profile.get("budget_min") is not None:
        low = max(low or 0, profile["budget_min"])
    if profile.get("budget_max") is not None:
        high = min(high, profile["budget_max"]) if high is not None else profile["budget_max"]
    effective_limit = min(body.limit, max(1, int(filters.get("requested_count") or body.limit)))
    products, source = retrieve_products(db, keywords, low, high, category, effective_limit)
    ranked = personalize_products(products, profile)
    ranked = rank_products_for_request(ranked, filters, effective_limit)
    active = any(profile.get(k) for k in ("preferred_categories", "preferred_brands", "avoided_brands", "preferred_retailers", "budget_min", "budget_max", "interests", "profile_notes"))
    return {
        "query": body.query,
        "interpretation": explanation,
        "source": source,
        "applied": {"keywords": keywords, "min_price": low, "max_price": high, "category": category},
        "intent": filters,
        "recommendation_summary": summarize_recommendations(ranked),
        "personalized": active,
        "agents": [
            {"name": "Intent Agent", "status": "complete", "task": "Extracted product type, budget, hard requirements, preferences, exclusions, and shopping goal."},
            {"name": "Profile Agent", "status": "complete", "task": "Applied the user's saved preferences." if active else "No saved preferences yet; used request details only."},
            {"name": "Product Research Agent", "status": "complete", "task": "Retrieved matching products from the catalog."},
            {"name": "Ranking Agent", "status": "complete", "task": "Ranked products using request fit, product evidence, and explainable profile signals."}
        ],
        "results": ranked
    }


# ---------- Saved searches ----------
@app.get("/saved-searches")
def list_saved_searches(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT id, query, created_at FROM saved_searches WHERE user_id = ? ORDER BY id DESC",
        (user["id"],),
    ).fetchall()
    return [dict(row) for row in rows]


@app.post("/saved-searches", status_code=201)
def create_saved_search(body: SavedSearchCreate, user: dict = Depends(get_current_user),
                        db: sqlite3.Connection = Depends(get_db)):
    query = body.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be blank")
    cur = db.execute("INSERT INTO saved_searches (user_id, query) VALUES (?, ?)",
                     (user["id"], query))
    db.commit()
    return {"id": cur.lastrowid, "query": query}


@app.delete("/saved-searches/{search_id}")
def delete_saved_search(search_id: int, user: dict = Depends(get_current_user),
                        db: sqlite3.Connection = Depends(get_db)):
    cur = db.execute("DELETE FROM saved_searches WHERE id = ? AND user_id = ?",
                     (search_id, user["id"]))
    db.commit()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Saved search not found")
    return {"message": "Saved search deleted"}

# ---------- Shared projects ----------
# The sharing module owns every /projects route, including membership and permissions.
# The module may be named sharing.py or shopping.py in the local project.
try:
    from . import sharing as project_sharing
except ImportError:
    try:
        import sharing as project_sharing
    except ImportError:
        import shopping as project_sharing

project_sharing.register(app, get_db, get_current_user, DB_PATH)

try:
    from . import accounts
except ImportError:
    import accounts

accounts.register(app, get_db, get_current_user, create_token, DB_PATH)
