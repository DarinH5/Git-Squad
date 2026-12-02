import streamlit as st

import api_auth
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
    </style>
    <h1 class="login_title">Welcome</h1>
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
        st.error(info)
        if st.button("Start over"):
            st.query_params.clear()
            st.rerun()
        return
    st.success(f"Google confirmed your email: {info['email']}")
    with st.form("google_signup_completion", enter_to_submit=True):
        name = st.text_input("Choose a username", value=info["suggested_name"], key="su_name",
                             help="We add a tag like #1234 so people with the same name can be told apart.")
        pw = st.text_input("Password (optional)", type="password", key="su_pw",
                           help="Leave both password fields blank to log in with Google only.")
        confirm_pw = st.text_input("Re-enter password", type="password", key="su_pw_confirm")
        submitted = st.form_submit_button("Create account", type="primary")
    if submitted:
        if pw != confirm_pw:
            st.error("Passwords do not match.")
            return
        ok, msg = api_auth.complete_signup(ticket, name, pw or None)
        if ok:
            st.query_params.clear()
            st.rerun()
        else:
            st.error(msg)


col1, col2, col3 = st.columns([1, 1, 1])
with col2:
    if message:
        st.error(message)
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
                st.caption("or log in with username/password")
            with st.form("login_form", enter_to_submit=True):
                ident = st.text_input("Username or email", key="li_ident", placeholder="Alex#1234")
                pw = st.text_input("Password", type="password", key="li_pw")
                submitted = st.form_submit_button("Log in")
            if submitted:
                ok, msg = api_auth.login(ident, pw)
                if ok:
                    st.rerun()
                else:
                    st.error(msg)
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
