import streamlit as st

import api
import api_auth

st.title("Recover your account")

# The page walks through two steps, remembered in session state:
#   no reset_email  -> step 1: ask for the email
#   reset_email set -> step 2: enter the emailed code and a new password
email = st.session_state.get("reset_email")

if st.session_state.pop("reset_done", False):
    st.success("Password updated. You can log in with it now.")
elif email is None:
    st.write("Enter the email address on your account and we'll send you a 6-digit code.")
    with st.form("reset_request"):
        typed = st.text_input("Email", key="rec_email")
        if st.form_submit_button("Send code"):
            if not typed.strip():
                st.error("Enter your email address.")
            else:
                ok, msg = api_auth.request_reset(typed)
                if ok:
                    st.session_state.reset_email = typed.strip()
                    st.rerun()
                else:
                    st.error(msg)
else:
    st.info(f"If an account uses {email}, we've sent it a 6-digit code. It expires in 10 minutes.")
    with st.form("reset_confirm"):
        code = st.text_input("6-digit code", key="rec_code", max_chars=10)
        new_pw = st.text_input("New password (8+ characters)", type="password", key="rec_pw")
        confirm = st.text_input("Confirm new password", type="password", key="rec_pw2")
        submitted = st.form_submit_button("Reset password")
    if submitted:
        if not (code and new_pw):
            st.error("Enter the code and a new password.")
        elif new_pw != confirm:
            st.error("The two passwords don't match.")
        else:
            ok, msg = api_auth.confirm_reset(email, code, new_pw)
            if ok:
                st.session_state.pop("reset_email", None)
                st.session_state.reset_done = True
                st.rerun()
            else:
                st.error(msg)
    c1, c2 = st.columns(2)
    if c1.button("Send a new code"):
        ok, msg = api_auth.request_reset(email)
        st.toast("If that email is on an account, a new code is on its way." if ok else msg)
    if c2.button("Use a different email"):
        st.session_state.pop("reset_email", None)
        st.rerun()

# Password-only accounts use the one-time recovery code shown at signup.
with st.expander("Recover with a recovery code"):
    with st.form("legacy_recover"):
        username = st.text_input("Username", key="leg_user")
        legacy_code = st.text_input("Recovery code", key="leg_code", placeholder="XXXX-XXXX-XXXX-XXXX")
        legacy_pw = st.text_input("New password (8+ characters)", type="password", key="leg_pw")
        legacy_go = st.form_submit_button("Reset with recovery code")
    if legacy_go:
        if not (username and legacy_code and legacy_pw):
            st.error("Fill in every field.")
        else:
            ok, msg, new_code = api.recover(username, legacy_code, legacy_pw)
            if ok:
                st.success("Password reset. Save your new recovery code:")
                st.code(new_code, language=None)
            else:
                st.error(msg)

if st.button("Back to login"):
    st.session_state.pop("reset_email", None)
    st.switch_page("pages/login_page.py")