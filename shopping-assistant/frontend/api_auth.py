"""Calls for signing in, creating accounts, and emailed codes.

Sits next to api.py and reuses its backend address (api.API) and its logged-in helpers
(api.get / api.post), so nothing in api.py has to change.
"""
import time
from urllib.parse import quote

import requests
import streamlit as st

import api


def handle_in_path(handle):
    """Usernames contain '#', which would cut a URL short. Always encode them when used in a URL path."""
    return quote(handle, safe="")


def _detail(response, fallback):
    try:
        detail = response.json().get("detail")
    except ValueError:
        return fallback
    return detail if isinstance(detail, str) else fallback


def _call(method, path, **kwargs):
    """A request that needs no login. Returns (response, error_message)."""
    try:
        return requests.request(method, f"{api.API}{path}", timeout=15, **kwargs), None
    except requests.RequestException:
        return None, "Can't reach the backend. Is it running?"


def _start_session(data):
    username = data.get("username")
    if not username:
        # An older backend's /login only returns the token, so ask who the token belongs to
        try:
            r = requests.get(f"{api.API}/me", headers={"Authorization": f"Bearer {data['access_token']}"}, timeout=15)
            username = r.json().get("username") if r.ok else None
        except (requests.RequestException, ValueError):
            username = None
    st.session_state.token = data["access_token"]
    st.session_state.username = username or "unknown"
    st.session_state.logged_in = True


# ---------- Settings, password login, Google sign-in ----------
def get_config():
    """{'google_enabled': bool, 'start_url': str} when the backend has the account routes.

    Otherwise {'error': 'unreachable'}, {'error': 'missing_routes'} (the backend is running but
    main.py never called accounts.register), or {'error': 'status_NNN'}.
    """
    r, err = _call("GET", "/auth/config")
    if r is None:
        return {"error": "unreachable"}
    if r.status_code == 404:
        return {"error": "missing_routes"}
    if not r.ok:
        return {"error": f"status_{r.status_code}"}
    return r.json()


def login(identifier, password):
    """Log in with a username (Alex#1234) or an email. Returns (ok, message)."""
    if not identifier.strip() or not password:
        return False, "Enter your username or email and your password."
    r, err = _call("POST", "/login", data={"username": identifier.strip(), "password": password})
    if r is None:
        return False, err
    if r.ok:
        _start_session(r.json())
        return True, ""
    return False, "Incorrect username/email or password."


def exchange_code(code):
    """Trade the one-time code from the Google redirect for a login. Returns (ok, message)."""
    r, err = _call("POST", "/auth/exchange", json={"code": code})
    if r is None:
        return False, err
    if r.ok:
        _start_session(r.json())
        return True, ""
    return False, _detail(r, "That sign-in link expired. Please try again.")


def signup_info(ticket):
    """Returns (ok, info_or_message). info has 'email' and 'suggested_name'."""
    r, err = _call("GET", "/auth/signup-info", params={"ticket": ticket})
    if r is None:
        return False, err
    return (True, r.json()) if r.ok else (False, _detail(r, "This sign-up link expired. Please start again."))


def complete_signup(ticket, name, password):
    """Finish creating an account after Google. Returns (ok, message)."""
    r, err = _call("POST", "/auth/google/complete", json={"ticket": ticket, "name": name, "password": password})
    if r is None:
        return False, err
    if r.ok:
        _start_session(r.json())
        return True, ""
    if r.status_code == 422 and not isinstance(r.json().get("detail"), str):
        return False, "Username must be 2-24 characters: letters, numbers, - and _. Password needs 8+ characters."
    return False, _detail(r, "Couldn't create the account.")


# ---------- Emailed codes (forgot password) ----------
def request_reset(email):
    r, err = _call("POST", "/auth/password-reset/request", json={"email": email.strip()})
    if r is None:
        return False, err
    return (True, r.json()["message"]) if r.ok else (False, f"Something went wrong ({r.status_code}).")


def confirm_reset(email, code, new_password):
    r, err = _call("POST", "/auth/password-reset/confirm",
                   json={"email": email.strip(), "code": code.strip(), "new_password": new_password})
    if r is None:
        return False, err
    if r.ok:
        return True, "Password updated."
    if r.status_code == 422 and not isinstance(r.json().get("detail"), str):
        return False, "Password must be 8-72 characters."
    return False, _detail(r, "That code is wrong or has expired.")


# ---------- Emailed codes (logged in) ----------
def request_change_code():
    """Returns (ok, email_hint_or_message)."""
    try:
        r = api.post("/me/password/request-code")
    except RuntimeError as exc:
        return False, str(exc)
    return (True, r.json()["email_hint"]) if r.ok else (False, _detail(r, "Couldn't send the code."))


def confirm_change_code(code, new_password):
    try:
        r = api.post("/me/password/confirm", body={"code": code.strip(), "new_password": new_password})
    except RuntimeError as exc:
        return False, str(exc)
    if r.ok:
        return True, "Password updated."
    if r.status_code == 422 and not isinstance(r.json().get("detail"), str):
        return False, "Password must be 8-72 characters."
    return False, _detail(r, "That code is wrong or has expired.")


def google_link_url():
    """A one-time Google link address for the logged-in user (kept for a few minutes so reruns reuse it)."""
    cached = st.session_state.get("google_link")
    me = st.session_state.get("username")
    # The address is tied to one account, so never reuse it for a different user
    if cached and cached[2] == me and time.time() - cached[1] < 480:
        return cached[0]
    try:
        r = api.post("/auth/google/link")
    except RuntimeError:
        return None
    if r.ok:
        st.session_state.google_link = (r.json()["url"], time.time(), me)
        return r.json()["url"]
    return None