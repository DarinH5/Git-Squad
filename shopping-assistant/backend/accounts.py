"""
Accounts: Google sign-in, usernames with a #tag, and one-time codes sent by email.

Hook it into main.py with these lines at the very bottom (after all other routes):

    import accounts
    accounts.register(app, get_db, get_current_user, create_token, DB_PATH)

It owns /login and /signup-style flows now, so DELETE the old /signup and /login routes from main.py
(register() stops with a clear message if they're still there).

How a Google sign-in works (the browser leaves Streamlit and comes back, so it's a new session):
  1. The "Continue with Google" button opens   <backend>/auth/google/start
  2. The backend remembers a random "state" and sends the browser to Google.
  3. Google sends the browser back to          <backend>/auth/google/callback?code=...&state=...
  4. The backend trades the code for the person's Google profile (server to server), then redirects
     to Streamlit with a ONE-TIME ticket in the URL:
        ?code=...     the account exists -> Streamlit trades it for a login token
        ?signup=...   new person -> Streamlit asks for a username, then the account is created
Tickets are single use and expire in minutes, so a copied URL is worthless.

Usernames look like  Alex#4821. The tag is assigned by the server so two people called Alex can be
told apart. The full handle is what's stored in users.username, so everything that already uses
usernames (login tokens, project invites) keeps working.
"""
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from typing import Optional
from urllib.parse import urlencode

import bcrypt
import requests
from fastapi import BackgroundTasks, Depends, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

from pathlib import Path

from backend import mailer

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

STATE_MINUTES = 10
LOGIN_TICKET_MINUTES = 2
SIGNUP_TICKET_MINUTES = 15
CODE_MINUTES = 10
CODE_MAX_ATTEMPTS = 5
CODE_COOLDOWN_SECONDS = 60
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,24}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NAME_RULES = "Username must be 2-24 characters: letters, numbers, - and _ (no spaces)."


# ---------- Settings (read from the environment each time, so a .env change just needs a restart) ----------
def env(name, default=""):
    return os.getenv(name, default).strip()


def frontend_url():
    return env("FRONTEND_URL", "http://localhost:8501").rstrip("/")


def backend_public_url():
    return env("BACKEND_PUBLIC_URL", "http://localhost:8000").rstrip("/")


def google_enabled():
    return bool(env("GOOGLE_CLIENT_ID") and env("GOOGLE_CLIENT_SECRET"))


def redirect_uri():
    return f"{backend_public_url()}/auth/google/callback"


# ---------- Time and hashing helpers ----------
def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(minutes=0, seconds=0):
    return (now() + dt.timedelta(minutes=minutes, seconds=seconds)).isoformat()


def is_expired(iso_text):
    return dt.datetime.fromisoformat(iso_text) <= now()


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt())


def verify_password(password, password_hash):
    try:
        return bcrypt.checkpw(password.encode(), password_hash)
    except ValueError:  # e.g. longer than bcrypt's 72-byte limit
        return False


DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt())  # so a wrong username takes as long as a wrong password


def check_new_password(password):
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")
    if len(password.encode()) > 72:
        raise HTTPException(status_code=422, detail="Password is too long.")


def mask_email(email):
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}"


# ---------- Database ----------
def init_tables(db_path):
    """Create the new tables and upgrade users in place (safe to run on every start)."""
    with sqlite3.connect(db_path) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(users)")]
        if "email" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "email_verified" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
        # Existing accounts have a password. Google-only accounts won't, so we keep track.
        if "has_password" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN has_password INTEGER NOT NULL DEFAULT 1")
        # One account per email (accounts without an email are ignored by this index)
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE email IS NOT NULL"
        )
        # Which Google account belongs to which user. Matched on Google's stable id, not the email.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auth_identities (
                provider TEXT NOT NULL,
                subject TEXT NOT NULL,
                user_id INTEGER NOT NULL REFERENCES users(id),
                email TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (provider, subject)
            )"""
        )
        # Random values that tie the trip to Google and back to the person who started it
        conn.execute(
            """CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                user_id INTEGER,
                expires_at TEXT NOT NULL
            )"""
        )
        # One-time hand-off tickets ('login' or 'signup'). Only a hash of the ticket is stored.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auth_tickets (
                token_hash TEXT PRIMARY KEY,
                purpose TEXT NOT NULL,
                user_id INTEGER,
                payload TEXT,
                expires_at TEXT NOT NULL
            )"""
        )
        # Six-digit codes sent by email. Only a keyed hash of the code is stored.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS email_codes (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                purpose TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                used INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )"""
        )


def purge_expired(db):
    """Housekeeping: remove anything that has expired."""
    t = now().isoformat()
    db.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (t,))
    db.execute("DELETE FROM auth_tickets WHERE expires_at <= ?", (t,))
    db.execute("DELETE FROM email_codes WHERE expires_at <= ?", (t,))
    db.commit()


# ---------- One-time tickets ----------
def new_ticket(db, purpose, minutes, user_id=None, payload=None):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO auth_tickets (token_hash, purpose, user_id, payload, expires_at) VALUES (?, ?, ?, ?, ?)",
        (sha(token), purpose, user_id, json.dumps(payload) if payload else None, stamp(minutes=minutes)),
    )
    db.commit()
    return token


def read_ticket(db, token, purpose):
    """Look at a ticket without using it up. Returns the row, or None if it's missing or expired."""
    row = db.execute(
        "SELECT * FROM auth_tickets WHERE token_hash = ? AND purpose = ?", (sha(token), purpose)
    ).fetchone()
    if row is None or is_expired(row["expires_at"]):
        return None
    return row


def use_ticket(db, token, purpose):
    """Use a ticket up. Returns the row once; any later attempt gets None."""
    row = read_ticket(db, token, purpose)
    if row is None:
        return None
    cur = db.execute("DELETE FROM auth_tickets WHERE token_hash = ?", (sha(token),))
    db.commit()
    return row if cur.rowcount == 1 else None


# ---------- Emailed codes ----------
def code_hash(user_id, purpose, code):
    key = (env("SECRET_KEY") or "dev-secret-key-for-local-development-only").encode()
    return hmac.new(key, f"{purpose}:{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def make_email_code(db, user_id, purpose):
    """Make a fresh 6-digit code. Returns None if one was sent less than a minute ago."""
    last = db.execute(
        "SELECT created_at FROM email_codes WHERE user_id = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
        (user_id, purpose),
    ).fetchone()
    if last and (now() - dt.datetime.fromisoformat(last["created_at"])).total_seconds() < CODE_COOLDOWN_SECONDS:
        return None
    db.execute("DELETE FROM email_codes WHERE user_id = ? AND purpose = ?", (user_id, purpose))
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.execute(
        "INSERT INTO email_codes (user_id, purpose, code_hash, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, purpose, code_hash(user_id, purpose, code), stamp(minutes=CODE_MINUTES), stamp()),
    )
    db.commit()
    return code


def check_email_code(db, user_id, purpose, submitted):
    """True once if the code is right. Wrong guesses are counted, and five of them kill the code."""
    row = db.execute(
        "SELECT id, code_hash, expires_at, attempts FROM email_codes "
        "WHERE user_id = ? AND purpose = ? AND used = 0 ORDER BY id DESC LIMIT 1",
        (user_id, purpose),
    ).fetchone()
    if row is None or is_expired(row["expires_at"]) or row["attempts"] >= CODE_MAX_ATTEMPTS:
        return False
    digits = re.sub(r"\D", "", submitted)
    if not hmac.compare_digest(code_hash(user_id, purpose, digits), row["code_hash"]):
        db.execute("UPDATE email_codes SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
        db.commit()
        return False
    cur = db.execute("UPDATE email_codes SET used = 1 WHERE id = ? AND used = 0", (row["id"],))
    db.commit()
    return cur.rowcount == 1


def code_email_text(code, username, what):
    return (
        f"Hi {username.split('#')[0]},\n\n"
        f"Your one-time code to {what} is:\n\n    {code}\n\n"
        f"It expires in {CODE_MINUTES} minutes and can only be used once.\n"
        "If you didn't ask for this, you can ignore this email. Your password has not been changed.\n"
    )


# ---------- Google ----------
def google_exchange(code):
    """Trade the one-time authorization code for the person's Google profile (server to server).

    Returns a dict with sub, email, email_verified and name. Tests replace this function.
    """
    token = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": env("GOOGLE_CLIENT_ID"),
            "client_secret": env("GOOGLE_CLIENT_SECRET"),
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        },
        timeout=10,
    )
    token.raise_for_status()
    profile = requests.get(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {token.json()['access_token']}"},
        timeout=10,
    )
    profile.raise_for_status()
    return profile.json()


def google_authorize_url(state):
    return GOOGLE_AUTH_URL + "?" + urlencode({
        "client_id": env("GOOGLE_CLIENT_ID"),
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",  # always let the person choose which Google account
    })


def new_state(db, mode, user_id=None):
    purge_expired(db)
    state = secrets.token_urlsafe(24)
    db.execute(
        "INSERT INTO oauth_states (state, mode, user_id, expires_at) VALUES (?, ?, ?, ?)",
        (state, mode, user_id, stamp(minutes=STATE_MINUTES)),
    )
    db.commit()
    return state


def use_state(db, state):
    row = db.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
    if row is None:
        return None
    cur = db.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
    db.commit()
    if cur.rowcount != 1 or is_expired(row["expires_at"]):
        return None
    return row


def back_to_site(**params):
    """Send the browser back to Streamlit. The address is fixed in settings, so it can't be tampered with."""
    return RedirectResponse(f"{frontend_url()}/?{urlencode(params)}", status_code=302)


# ---------- Usernames with tags ----------
def suggest_name(google_name, email):
    base = re.sub(r"[^A-Za-z0-9_-]", "", (google_name or "").replace(" ", ""))
    if len(base) < 2:
        base = re.sub(r"[^A-Za-z0-9_-]", "", email.split("@")[0])
    return (base[:24] or "user") if len(base) >= 2 else "user"


def create_user(db, name, email, password, google_sub):
    """Create the account and its Google link. Returns (user_id, handle like 'Alex#4821')."""
    password_hash = hash_password(password or secrets.token_urlsafe(32))
    for _ in range(60):
        handle = f"{name}#{secrets.randbelow(9999) + 1:04d}"
        if db.execute("SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (handle,)).fetchone():
            continue
        try:
            cur = db.execute(
                "INSERT INTO users (username, password_hash, email, email_verified, has_password) "
                "VALUES (?, ?, ?, 1, ?)",
                (handle, password_hash, email, 1 if password else 0),
            )
            db.execute(
                "INSERT INTO auth_identities (provider, subject, user_id, email) VALUES ('google', ?, ?, ?)",
                (google_sub, cur.lastrowid, email),
            )
            db.commit()
            return cur.lastrowid, handle
        except sqlite3.IntegrityError as exc:
            db.rollback()
            if "email" in str(exc) or "auth_identities" in str(exc):
                raise HTTPException(status_code=409, detail="An account already exists for this Google account.")
    raise HTTPException(status_code=503, detail="Couldn't find a free tag for that name. Try another name.")


# ---------- Request bodies ----------
class ExchangeRequest(BaseModel):
    code: str = Field(max_length=200)


class CompleteSignup(BaseModel):
    ticket: str = Field(max_length=200)
    name: str = Field(max_length=60)
    password: Optional[str] = Field(default=None, max_length=72)


class DeleteAccount(BaseModel):
    username: str = Field(max_length=64)  # typed back as the "are you sure" step
    password: Optional[str] = Field(default=None, max_length=200)  # needed unless the account is Google-only


def erase_user(db, user_id):
    """Remove one person and everything that belongs to them. The caller commits.

    - Collections they own are deleted (with their items and members), also for people they were shared with.
    - They disappear from other people's collections. Items they added, claimed, bought or wrote notes on
      stay, but lose their name (a claim or purchase by them is cleared, so the item becomes "still needed").
    """
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def columns(table):
        return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}

    def run(table, sql, *args, needs=()):
        if table in tables and set(needs) <= columns(table):
            db.execute(sql, args)

    if "projects" in tables:
        owned = [row[0] for row in db.execute("SELECT id FROM projects WHERE user_id = ?", (user_id,))]
        for project_id in owned:
            run("project_items", "DELETE FROM project_items WHERE project_id = ?", project_id)
            run("project_members", "DELETE FROM project_members WHERE project_id = ?", project_id)
        run("projects", "DELETE FROM projects WHERE user_id = ?", user_id)
    run("project_members", "DELETE FROM project_members WHERE user_id = ?", user_id)
    run("project_members", "UPDATE project_members SET invited_by = NULL WHERE invited_by = ?", user_id)
    run("project_items", "UPDATE project_items SET added_by = NULL WHERE added_by = ?", user_id, needs=("added_by",))
    run("project_items", "UPDATE project_items SET claimed_by = NULL, claimed_at = NULL WHERE claimed_by = ?",
        user_id, needs=("claimed_by", "claimed_at"))
    run("project_items", "UPDATE project_items SET purchased_by = NULL, purchased_at = NULL WHERE purchased_by = ?",
        user_id, needs=("purchased_by", "purchased_at"))
    run("project_items", "UPDATE project_items SET note_by = NULL WHERE note_by = ?", user_id, needs=("note_by",))
    run("saved_searches", "DELETE FROM saved_searches WHERE user_id = ?", user_id)
    run("auth_identities", "DELETE FROM auth_identities WHERE user_id = ?", user_id)
    run("email_codes", "DELETE FROM email_codes WHERE user_id = ?", user_id)
    run("auth_tickets", "DELETE FROM auth_tickets WHERE user_id = ?", user_id)
    run("oauth_states", "DELETE FROM oauth_states WHERE user_id = ?", user_id)
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))


class EmailRequest(BaseModel):
    email: str = Field(max_length=254)


class ResetConfirm(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(max_length=20)
    new_password: str = Field(max_length=72)


class ChangeConfirm(BaseModel):
    code: str = Field(max_length=20)
    new_password: str = Field(max_length=72)


def load_env_files():
    """Read backend/.env (next to this file) and a .env one folder up, if they exist.

    Settings already in the environment win. Returns the files that were read, so startup can report them.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return []
    here = Path(__file__).resolve().parent
    read = []
    for folder in (here, here.parent):
        env_file = folder / ".env"
        if env_file.is_file():
            load_dotenv(env_file, override=False)
            read.append(str(env_file))
    return read


def report_setup(env_files):
    """Print what the server found, so a missing setting is obvious in the terminal."""
    if google_enabled():
        print(f"[accounts] Google sign-in: ON (client id ends ...{env('GOOGLE_CLIENT_ID')[-8:]})")
        print(f"[accounts] Redirect URI to register in Google Cloud: {redirect_uri()}")
    else:
        missing = [n for n in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET") if not env(n)]
        print(f"[accounts] Google sign-in: OFF. Missing or empty: {', '.join(missing)}")
        print(f"[accounts]   .env files read: {', '.join(env_files) if env_files else 'NONE FOUND'}")
        print(f"[accounts]   Put the settings in {Path(__file__).resolve().parent / '.env'} and restart the backend")
        print("[accounts]   (--reload only watches .py files, so it does not notice .env changes)")
    print(f"[accounts] Email mode: {env('EMAIL_MODE', 'console')}")


def register(app, get_db, get_current_user, create_token, db_path):
    env_files = load_env_files()
    # Fail early, with a clear message, if the old routes are still in main.py
    existing = {(m, r.path) for r in app.routes for m in (getattr(r, "methods", None) or ())}
    for method, path in (("POST", "/login"), ("POST", "/signup")):
        if (method, path) in existing:
            raise RuntimeError(f"Delete the old {method} {path} route from main.py: accounts.py replaces it.")
    init_tables(db_path)
    report_setup(env_files)

    def session_for(handle):
        return {"access_token": create_token(handle), "token_type": "bearer", "username": handle}

    # ---------- Settings the frontend needs ----------
    @app.get("/auth/config")
    def auth_config():
        return {"google_enabled": google_enabled(), "start_url": f"{backend_public_url()}/auth/google/start"}

    # ---------- Google sign-in ----------
    @app.get("/auth/google/start")
    def google_start(db: sqlite3.Connection = Depends(get_db)):
        if not google_enabled():
            return back_to_site(auth_error="google_not_configured")
        return RedirectResponse(google_authorize_url(new_state(db, "login")), status_code=302)

    @app.post("/auth/google/link")
    def google_link(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
        """Logged-in users (for example older accounts) connect their Google account."""
        if not google_enabled():
            raise HTTPException(status_code=503, detail="Google sign-in isn't set up on this server.")
        return {"url": google_authorize_url(new_state(db, "link", user["id"]))}

    @app.get("/auth/google/callback")
    def google_callback(
        code: Optional[str] = None,
        state: Optional[str] = None,
        error: Optional[str] = None,
        db: sqlite3.Connection = Depends(get_db),
    ):
        if error or not code or not state:
            return back_to_site(auth_error="google_cancelled")
        saved = use_state(db, state)
        if saved is None:
            return back_to_site(auth_error="state_invalid")
        try:
            profile = google_exchange(code)
        except Exception:
            return back_to_site(auth_error="google_failed")
        email = str(profile.get("email") or "").strip().lower()
        sub = str(profile.get("sub") or "")
        if not sub or not email or profile.get("email_verified") not in (True, "true"):
            return back_to_site(auth_error="email_unverified")

        identity = db.execute(
            "SELECT user_id FROM auth_identities WHERE provider = 'google' AND subject = ?", (sub,)
        ).fetchone()

        if saved["mode"] == "link":
            user_id = saved["user_id"]
            me = db.execute("SELECT email, email_verified FROM users WHERE id = ?", (user_id,)).fetchone()
            if me is None:
                return back_to_site(auth_error="state_invalid")
            if identity and identity["user_id"] != user_id:
                return back_to_site(auth_error="google_already_linked")
            if me["email"] and me["email_verified"] and me["email"] != email:
                return back_to_site(auth_error="email_mismatch")
            if db.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, user_id)).fetchone():
                return back_to_site(auth_error="email_in_use")
            db.execute(
                "INSERT OR IGNORE INTO auth_identities (provider, subject, user_id, email) VALUES ('google', ?, ?, ?)",
                (sub, user_id, email),
            )
            db.execute("UPDATE users SET email = ?, email_verified = 1 WHERE id = ?", (email, user_id))
            db.commit()
            # The browser left Streamlit, so sign the person straight back in
            return back_to_site(code=new_ticket(db, "login", LOGIN_TICKET_MINUTES, user_id=user_id), linked="1")

        if identity:  # a returning Google user
            return back_to_site(code=new_ticket(db, "login", LOGIN_TICKET_MINUTES, user_id=identity["user_id"]))
        if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            return back_to_site(auth_error="email_in_use")
        # A new person: they still need to pick a username
        ticket = new_ticket(
            db, "signup", SIGNUP_TICKET_MINUTES,
            payload={"sub": sub, "email": email, "name": profile.get("name") or ""},
        )
        return back_to_site(signup=ticket)

    @app.post("/auth/exchange")
    def exchange(body: ExchangeRequest, db: sqlite3.Connection = Depends(get_db)):
        """Trade a one-time login ticket for a login token."""
        ticket = use_ticket(db, body.code, "login")
        if ticket is None:
            raise HTTPException(status_code=400, detail="That sign-in link expired. Please try again.")
        row = db.execute("SELECT username FROM users WHERE id = ?", (ticket["user_id"],)).fetchone()
        if row is None:
            raise HTTPException(status_code=400, detail="That account no longer exists.")
        return session_for(row["username"])

    @app.get("/auth/signup-info")
    def signup_info(ticket: str, db: sqlite3.Connection = Depends(get_db)):
        row = read_ticket(db, ticket, "signup")
        if row is None:
            raise HTTPException(status_code=404, detail="This sign-up link expired. Please start again.")
        info = json.loads(row["payload"])
        return {"email": info["email"], "suggested_name": suggest_name(info["name"], info["email"])}

    @app.post("/auth/google/complete")
    def complete_signup(body: CompleteSignup, db: sqlite3.Connection = Depends(get_db)):
        """Final step for a new person: choose a username (and optionally a password)."""
        row = read_ticket(db, body.ticket, "signup")
        if row is None:
            raise HTTPException(status_code=400, detail="This sign-up link expired. Please start again.")
        name = body.name.strip()
        if not NAME_RE.match(name):
            raise HTTPException(status_code=422, detail=NAME_RULES)
        if body.password:
            check_new_password(body.password)
        if use_ticket(db, body.ticket, "signup") is None:  # validated first, so a typo doesn't burn the ticket
            raise HTTPException(status_code=400, detail="This sign-up link expired. Please start again.")
        info = json.loads(row["payload"])
        _, handle = create_user(db, name, info["email"], body.password or None, info["sub"])
        return session_for(handle)

    # ---------- Logging in with a password ----------
    @app.post("/login")
    def login(form: OAuth2PasswordRequestForm = Depends(), db: sqlite3.Connection = Depends(get_db)):
        """Log in with a username (like Alex#4821) or an email, plus a password."""
        who = form.username.strip()
        if "@" in who:
            row = db.execute(
                "SELECT username, password_hash, has_password FROM users WHERE email = ?", (who.lower(),)
            ).fetchone()
        else:
            row = db.execute(
                "SELECT username, password_hash, has_password FROM users WHERE username = ? COLLATE NOCASE", (who,)
            ).fetchone()
        usable = row is not None and bool(row["has_password"])
        ok = verify_password(form.password, row["password_hash"] if usable else DUMMY_HASH)
        # One message for every failure, so it doesn't reveal which accounts exist
        if not usable or not ok:
            raise HTTPException(status_code=401, detail="Incorrect username or password")
        return session_for(row["username"])

    # ---------- Account info ----------
    @app.get("/me/account")
    def my_account(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
        row = db.execute(
            "SELECT username, email, email_verified, has_password FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
        linked = db.execute(
            "SELECT 1 FROM auth_identities WHERE provider = 'google' AND user_id = ?", (user["id"],)
        ).fetchone()
        return {
            "username": row["username"], "email": row["email"], "email_verified": bool(row["email_verified"]),
            "has_password": bool(row["has_password"]), "google_linked": linked is not None,
        }

    # ---------- Delete the account (permanent) ----------
    @app.post("/me/delete")
    def delete_account(
        body: DeleteAccount,
        user: dict = Depends(get_current_user),
        db: sqlite3.Connection = Depends(get_db),
    ):
        row = db.execute(
            "SELECT username, password_hash, has_password FROM users WHERE id = ?", (user["id"],)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Account not found")
        if body.username.strip() != row["username"]:
            raise HTTPException(status_code=400, detail="Type your username exactly to confirm.")
        if row["has_password"] and not (body.password and verify_password(body.password, row["password_hash"])):
            raise HTTPException(status_code=400, detail="That password isn't right.")
        erase_user(db, user["id"])
        db.commit()
        return {"message": "Your account has been deleted."}

    # ---------- Forgot password (not logged in): email a code, then set a new password ----------
    @app.post("/auth/password-reset/request")
    def reset_request(body: EmailRequest, background: BackgroundTasks, db: sqlite3.Connection = Depends(get_db)):
        email = body.email.strip().lower()
        row = None
        if EMAIL_RE.match(email):
            row = db.execute(
                "SELECT id, username FROM users WHERE email = ? AND email_verified = 1", (email,)
            ).fetchone()
        if row:
            code = make_email_code(db, row["id"], "password_reset")
            if code:
                background.add_task(
                    mailer.send_email, email, "Your password reset code",
                    code_email_text(code, row["username"], "reset your password"),
                )
        # Same answer whether or not an account exists, so this can't be used to look up emails
        return {"message": "If an account uses that email, we've sent it a 6-digit code."}

    @app.post("/auth/password-reset/confirm")
    def reset_confirm(body: ResetConfirm, db: sqlite3.Connection = Depends(get_db)):
        check_new_password(body.new_password)
        row = db.execute(
            "SELECT id FROM users WHERE email = ? AND email_verified = 1", (body.email.strip().lower(),)
        ).fetchone()
        if row is None or not check_email_code(db, row["id"], "password_reset", body.code):
            raise HTTPException(status_code=400, detail="That code is wrong or has expired.")
        db.execute(
            "UPDATE users SET password_hash = ?, has_password = 1 WHERE id = ?",
            (hash_password(body.new_password), row["id"]),
        )
        db.execute("DELETE FROM email_codes WHERE user_id = ? AND purpose = 'password_reset'", (row["id"],))
        db.commit()
        return {"message": "Password updated"}

    # ---------- Change (or set) a password while logged in: also needs an emailed code ----------
    @app.post("/me/password/request-code")
    def change_request(
        background: BackgroundTasks,
        user: dict = Depends(get_current_user),
        db: sqlite3.Connection = Depends(get_db),
    ):
        row = db.execute("SELECT email, email_verified FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row["email"] or not row["email_verified"]:
            raise HTTPException(status_code=400, detail="Link your Google account first, so we have a verified email.")
        code = make_email_code(db, user["id"], "password_change")
        if code is None:
            raise HTTPException(status_code=429, detail="Please wait a minute before asking for another code.")
        background.add_task(
            mailer.send_email, row["email"], "Your password change code",
            code_email_text(code, user["username"], "change your password"),
        )
        return {"message": "Code sent", "email_hint": mask_email(row["email"])}

    @app.post("/me/password/confirm")
    def change_confirm(
        body: ChangeConfirm,
        user: dict = Depends(get_current_user),
        db: sqlite3.Connection = Depends(get_db),
    ):
        check_new_password(body.new_password)
        if not check_email_code(db, user["id"], "password_change", body.code):
            raise HTTPException(status_code=400, detail="That code is wrong or has expired.")
        db.execute(
            "UPDATE users SET password_hash = ?, has_password = 1 WHERE id = ?",
            (hash_password(body.new_password), user["id"]),
        )
        db.execute("DELETE FROM email_codes WHERE user_id = ? AND purpose = 'password_change'", (user["id"],))
        db.commit()
        return {"message": "Password updated"}
