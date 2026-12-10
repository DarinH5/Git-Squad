from pathlib import Path

import streamlit as st

import api_auth
from components import mascot_error
from components_account import google_button

# What each error code from the Google trip means for the person
ERRORS = {
    "google_not_configured": "Google sign-in isn't set up on this server yet.",
    "google_cancelled": "Google sign-in was cancelled. You can try again.",
    "state_invalid": "That sign-in attempt expired. Please try again.",
    "google_failed": "Couldn't reach Google. Please try again.",
    "email_unverified": "Google says that email address isn't verified, so we can't use it.",
    "google_already_linked": "That Google account is already linked to a different account.",
    "email_in_use": "An account already uses that email address.",
    "email_mismatch": "That Google account uses a different email than this account.",
}

st.markdown("""
    <style>
        .login_title { text-align: center; font-size: 5rem !important; }
        div[data-testid="stTextInput"] label { display: block !important; text-align: center !important; }
        /* Log in / Create account: two equal, centred tabs. The active one (and the one under the cursor) glows. */
        .stApp .stTabs [role="tablist"], .stApp .stTabs [role="tablist"] > div { overflow: visible !important; }
        .stApp .stTabs [role="tablist"] { display: grid !important; width: 100%; padding: 6px 2px 10px 2px; grid-template-columns: 1fr 1fr; gap: 0.6rem; }
        .stApp [data-baseweb="tab-highlight"], .stApp [data-baseweb="tab-border"], .stApp .react-aria-SelectionIndicator { display: none !important; }
        .stApp .stTabs [role="tab"] {
            justify-content: center; padding: 0.65rem 0.5rem !important; border-radius: 10px;
            border: 1px solid var(--border, #cccccc) !important; background: var(--surface, #ffffff) !important;
            transition: box-shadow 0.15s, border-color 0.15s;
        }
        .stApp .stTabs [role="tab"] p { font-weight: 600; margin: 0; color: var(--muted, #666666) !important; }
        .stApp .stTabs [role="tab"]:hover {
            border-color: var(--accent, #444444) !important;
            box-shadow: 0 0 10px color-mix(in srgb, var(--accent, #444444) 45%, transparent);
        }
        .stApp .stTabs [role="tab"][aria-selected="true"] {
            border: 2px solid var(--accent, #444444) !important;
            box-shadow: 0 0 16px color-mix(in srgb, var(--accent, #444444) 55%, transparent);
        }
        .stApp .stTabs [role="tab"][aria-selected="true"] p { color: var(--text, #111111) !important; }
        /* The main Log in button spans the form; Forgot password? is a quiet centred link underneath */
        .stApp [data-testid="stForm"] [data-testid="stElementContainer"]:has(.stFormSubmitButton), .stApp [data-testid="stForm"] .stFormSubmitButton { width: 100% !important; }
        .stApp [data-testid="stForm"] .stFormSubmitButton > button { width: 100%; padding: 0.6rem 1rem; font-weight: 600; }
        .stApp [class*="st-key-forgot"] { display: flex; flex-direction: column; align-items: center; }
        .stApp [class*="st-key-forgot"] .stButton > button:not([kind="primary"]):not(:disabled) {
            border-color: transparent !important; background: transparent !important; box-shadow: none;
            color: var(--muted, #666666) !important; text-decoration: underline; text-underline-offset: 3px;
        }
        .stApp [class*="st-key-forgot"] .stButton > button:not([kind="primary"]):not(:disabled):hover {
            background: transparent !important; border-color: transparent !important;
            color: var(--accent, #444444) !important; text-decoration-thickness: 2px;
        }
        .stApp [class*="st-key-forgot"] .stButton > button:not([kind="primary"]):not(:disabled):hover * {
            color: var(--accent, #444444) !important;
        }
        .stApp [data-testid="stCaptionContainer"] { text-align: center; }
        /* The logo: centred, and kept crisp because it is pixel art */
        .stApp [data-testid="stElementContainer"]:has([data-testid="stImage"]) { width: 100% !important; display: flex; justify-content: center; }
        .stApp [data-testid="stFullScreenFrame"]:has([data-testid="stImage"]) { display: flex; justify-content: center; width: 100%; }
        .stApp [data-testid="stImage"] { margin: 0 auto 0.5rem auto; }
        .stApp [data-testid="stImage"] img { image-rendering: pixelated; }
    </style>
""", unsafe_allow_html=True)

# ---- Coming back from Google: the address carries a one-time ticket or an error code ----
code = st.query_params.get("code")
ticket = st.query_params.get("signup")
error_code = st.query_params.get("auth_error")
message = None
if error_code:
    message = ERRORS.get(error_code, "Google sign-in failed. Please try again.")
    st.query_params.clear()
if code:
    ok, msg = api_auth.exchange_code(code)
    st.query_params.clear()
    if ok:
        st.rerun()  # app.py reruns and shows the logged-in pages
    message = msg


def show_signup_completion(ticket):
    """A new person came back from Google: pick a username (and optionally a password)."""
    ok, info = api_auth.signup_info(ticket)
    if not ok:
        mascot_error(info)
        with st.container(key="forgot_link"):
            if st.button("Start over"):
                st.query_params.clear()
                st.rerun()
        return
    st.markdown(
        "<div style='text-align:center; margin: 0.25rem 0 1rem 0'>"
        "<div style='font-size: 1.6rem; font-weight: 700'>One last step</div>"
        "<div style='color: var(--muted, #666666)'>Choose a username to finish creating your account.</div>"
        "</div>",
        unsafe_allow_html=True,
    )
    st.caption(f":material/check_circle: Google confirmed {info['email'].replace('@', '&#64;')}")
    with st.form("signup_complete_form"):
        name = st.text_input("Choose a username", value=info["suggested_name"], key="su_name")
        st.caption("We add a tag like #1234 so people with the same name can be told apart.")
        pw = st.text_input("Password", type="password", key="su_pw")
        submitted = st.form_submit_button("Create account", type="primary")
    if submitted:
        ok, msg = api_auth.complete_signup(ticket, name, pw or None)
        if ok:
            st.query_params.clear()
            st.rerun()
        else:
            mascot_error(msg)
    with st.container(key="forgot_link"):  # same quiet link style as "Forgot password?"
        if st.button("Start over"):
            st.query_params.clear()
            st.rerun()


LOGO = Path(__file__).resolve().parent.parent / "assets" / "logo.png"

col1, col2, col3 = st.columns([1, 1.4, 1])  # the form sits in the middle
with col2:
    if LOGO.exists():
        st.image(str(LOGO), width=763)
    else:  # no logo file yet: fall back to the name as text
        st.markdown('<h1 class="login_title">ShopWiseAI</h1>', unsafe_allow_html=True)
    if message:
        mascot_error(message)
    if ticket:
        show_signup_completion(ticket)
    else:
        config = api_auth.get_config()
        backend_problem = "error" in config
        if backend_problem:
            st.warning({
                "unreachable": "Can't reach the backend. Is it running?",
                "missing_routes": "The backend is running, but it doesn't have the account routes. "
                                  "Add the accounts.register(...) line to main.py and restart it (see SETUP_AUTH.md).",
            }.get(config["error"], f"The backend gave an unexpected answer ({config['error']})."))
            config = {"google_enabled": False, "start_url": ""}
        login_tab, signup_tab = st.tabs(["Log in", "Create account"])

        with login_tab:
            if config["google_enabled"]:
                google_button(config["start_url"], "Continue with Google")
                st.markdown("<div style='text-align:center; color: var(--muted, #666666); font-size: 0.85rem; margin-bottom: 0.5rem'>or log in with username and password</div>", unsafe_allow_html=True)
            with st.form("login_form"):
                ident = st.text_input("Username or email", key="li_ident", placeholder="Alex#1234")
                pw = st.text_input("Password", type="password", key="li_pw")
                submitted = st.form_submit_button("Log in", type="primary")
            if submitted:
                ok, msg = api_auth.login(ident, pw)
                if ok:
                    st.rerun()
                else:
                    mascot_error(msg)
            with st.container(key="forgot_link"):
                if st.button("Forgot password?"):
                    st.switch_page("pages/recover_page.py")

        with signup_tab:
            st.write("Create your account with Google. It verifies your email, which is how you'll "
                     "reset your password later. You'll choose your own username next.")
            if config["google_enabled"]:
                google_button(config["start_url"], "Sign up with Google")
            elif not backend_problem:
                st.info("Google sign-in isn't set up on this server yet. Developers: add GOOGLE_CLIENT_ID and "
                        "GOOGLE_CLIENT_SECRET to backend/.env, then restart the backend (see SETUP_AUTH.md).")
