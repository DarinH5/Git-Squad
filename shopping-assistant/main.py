"""
FastAPI + SQLite auth backend (JWT + bcrypt).

Install:  pip install fastapi uvicorn pyjwt bcrypt python-multipart
Run:      SECRET_KEY="long-random-string" uvicorn main:app --reload
Docs:     http://localhost:8000/docs  (you can test signup/login here)
"""
import os
import re
import secrets
import sqlite3
import datetime as dt
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")  # set a real one!
ALGORITHM = "HS256"
TOKEN_MINUTES = 60
DB_PATH = "shop.db"

app = FastAPI(title="Shopping Assistant API")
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


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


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
@app.get("/me")
def me(user: dict = Depends(get_current_user)):
    return user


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


@app.get("/search")
def search(
    q: str = "",
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    category: Optional[str] = None,
    limit: int = 12,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return search_products(db, q, min_price, max_price, category, limit)


@app.get("/categories")
def categories(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
    return [r["category"] for r in rows]


# ---------- Accounts (Google sign-in, #tags, email codes) and project sharing ----------
import accounts
import sharing

accounts.register(app, get_db, get_current_user, create_token, DB_PATH)
sharing.register(app, get_db, get_current_user, DB_PATH)